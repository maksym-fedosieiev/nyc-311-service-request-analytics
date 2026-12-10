"""Stage monthly intake and reconcile SQL against independent calculations on raw rows."""

from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
import csv
from io import StringIO
from pathlib import Path
import sqlite3
from zoneinfo import ZoneInfo

from .control import parse_clock
from .diagnose import format_pct, optional_rate
from .monthly_scope import periods
from .stage import classify_close, local_timestamp, projection_rows


SQL = Path(__file__).resolve().parents[1] / "sql"
KEY_FIELDS = ("intake_month", "complaint_type", "window_days")
COUNT_FIELDS = ("source_rows", "mature", "immature", "unknown", "known", "timely",
                "recorded_after_cutoff", "known_not_timely")


@dataclass(frozen=True)
class MonthlyRecord:
    key: str
    category: str
    opened: datetime
    closed: datetime | None
    close_state: str
    close_reason: str
    status: str
    blank_close: bool
    opened_clock_kind: str
    closed_clock_kind: str

    @property
    def cohort(self) -> tuple[str, str]:
        return (self.opened.date().isoformat()[:7], self.category)


def clock_kind(stamp: datetime | None, zone: ZoneInfo) -> str:
    if stamp is None:
        return "absent_or_invalid"
    instants = set()
    for fold in (0, 1):
        utc = stamp.replace(tzinfo=zone, fold=fold).astimezone(timezone.utc)
        local = utc.astimezone(zone).replace(tzinfo=None)
        if local == stamp:
            instants.add(utc)
    return ("nonexistent", "unique", "ambiguous")[len(instants)]


def stage_monthly(blobs: list[bytes], timezone_name: str) -> dict[tuple[str, str], list[MonthlyRecord]]:
    groups: dict[tuple[str, str], list[MonthlyRecord]] = defaultdict(list)
    zone = ZoneInfo(timezone_name)
    for body in blobs:
        for key, created, raw_closed, _, category, _, status in projection_rows(body):
            opened = local_timestamp(created)
            closed = local_timestamp(raw_closed)
            if opened is None:
                raise ValueError("A staged intake timestamp is invalid.")
            state, reason = classify_close(raw_closed, status, opened, closed)
            record = MonthlyRecord(
                key, category, opened, closed if state == "recorded" else None, state, reason,
                status, not raw_closed, clock_kind(opened, zone), clock_kind(closed, zone),
            )
            groups[record.cohort].append(record)
    return dict(groups)


def grid_keys(scope: dict):
    return [(period, label) for period in periods(scope) for label in sorted(scope["categories"])]


def populate(db: sqlite3.Connection, groups: dict, scope: dict) -> None:
    db.row_factory = sqlite3.Row
    db.executescript((SQL / "monthly_schema.sql").read_text(encoding="utf-8"))
    db.executemany(
        """INSERT INTO monthly_requests (
            request_key, intake_month, complaint_type, opened_at, closed_at, close_state
        ) VALUES (?, ?, ?, ?, ?, ?)""",
        ((record.key, month, label, record.opened.isoformat(timespec="microseconds"),
          record.closed.isoformat(timespec="microseconds") if record.closed else None, record.close_state)
         for (month, label), rows in groups.items() for record in rows),
    )
    db.executemany(
        "INSERT INTO monthly_cohort_grid VALUES (?, ?, ?, ?)",
        ((period.key, complaint, days, period.cutoff(days).isoformat())
         for period, complaint in grid_keys(scope) for days in scope["followup_days"]),
    )


def sql_cohorts(db: sqlite3.Connection, scope: dict) -> list[dict]:
    query = (SQL / "monthly_cohorts.sql").read_text(encoding="utf-8")
    totals = []
    for item in db.execute(query):
        row = dict(item)
        if (row["source_rows"] != row["mature"] + row["immature"]
                or row["mature"] != row["known"] + row["unknown"]
                or not 0 <= row["timely"] <= row["known"]):
            raise ValueError("An analytical cohort count identity failed.")
        row.update(rate_pct=format_pct(optional_rate(row["timely"], row["known"])),
                   lower_pct=format_pct(optional_rate(row["timely"], row["mature"])),
                   upper_pct=format_pct(optional_rate(row["timely"] + row["unknown"], row["mature"])))
        totals.append({"analysis_version": scope["analysis_version"], **row})
    return totals


def independent_cohorts(pages: list[bytes], scope: dict) -> tuple[dict, Counter]:
    """Parse raw CSV separately and compare elapsed calendar dates against inclusive limits."""
    entries = defaultdict(list)
    weekdays: Counter = Counter()
    for body in pages:
        reader = csv.DictReader(StringIO(body.decode("utf-8-sig"), newline=""), strict=True)
        for record in reader:
            created = parse_clock(record["created_date"])
            if created is None:
                raise ValueError("Reference cannot parse the source intake date.")
            opened_day = created.date()
            closed = parse_clock(record["closed_date"])
            state = record["status"]
            if not record["closed_date"]:
                known = state in ("Open", "Assigned", "In Progress", "Pending")
            else:
                known = state == "Closed" and closed is not None and closed >= created
            close_day = closed.date() if known and closed is not None else None
            month = opened_day.strftime("%Y-%m")
            category = record["complaint_type"]
            entries[month, category].append((opened_day, close_day, known))
            weekdays[month, category, opened_day.isoweekday()] += 1
    output = {}
    for period, label in grid_keys(scope):
        for days in scope["followup_days"]:
            cutoff = period.last_day + timedelta(days=days)
            counts = dict.fromkeys(COUNT_FIELDS, 0)
            for opened_day, closed_day, known in entries[period.key, label]:
                counts["source_rows"] += 1
                if closed_day is not None and closed_day > cutoff:
                    counts["recorded_after_cutoff"] += 1
                if (cutoff - opened_day).days < days:
                    counts["immature"] += 1
                else:
                    counts["mature"] += 1
                    if not known:
                        counts["unknown"] += 1
                    else:
                        counts["known"] += 1
                        if closed_day is not None and (closed_day - opened_day).days <= days:
                            counts["timely"] += 1
                        else:
                            counts["known_not_timely"] += 1
            output[period.key, label, days] = {"cutoff_date": cutoff.isoformat(), **counts}
    return output, weekdays


def reconcile_cohorts(rows: list[dict], control: dict) -> list[dict]:
    actual = {tuple(row[field] for field in KEY_FIELDS): row for row in rows}
    if len(actual) != len(rows) or actual.keys() != control.keys():
        raise ValueError("SQL and reference have different cohort grids.")
    evidence = []
    for key, row in actual.items():
        other = control[key]
        if row["cutoff_date"] != other["cutoff_date"]:
            raise ValueError(f"SQL and Python disagree on the cutoff for {key}.")
        delta = {f"delta_{field}": row[field] - other[field] for field in COUNT_FIELDS}
        ratios = {
            "rate_pct": (other["timely"], other["known"]),
            "lower_pct": (other["timely"], other["mature"]),
            "upper_pct": (other["timely"] + other["unknown"], other["mature"]),
        }
        if any(delta.values()) or any(row[name] != format_pct(optional_rate(*values)) for name, values in ratios.items()):
            raise ValueError(f"SQL and raw Python estimates diverge for {key}.")
        evidence.append({**dict(zip(KEY_FIELDS, key)), "cutoff_date": row["cutoff_date"], **delta,
                         "rate_comparisons": len(ratios), "state": "PASS"})
    return evidence


def iso_timestamp_day(value: str) -> date:
    return date.fromisoformat(value[:10])
