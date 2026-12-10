"""Profile monthly intake and recorded closure timing with checked group totals."""

from collections import Counter, defaultdict
from datetime import timedelta
from math import ceil
import sqlite3

from .diagnose import format_pct, optional_rate
from .monthly_core import grid_keys, iso_timestamp_day
from .stage import COMPATIBLE_OPEN


BANDS = (("same_day", 0, 0), ("days_1_7", 1, 7), ("days_8_14", 8, 14),
         ("days_15_30", 15, 30))


def nearest(values: list, quantile: float):
    return values[ceil(len(values) * quantile) - 1] if values else None


def count_checks(actual, expected, label, checks: Counter) -> None:
    if actual != expected:
        raise ValueError(f"Diagnostic reconciliation failed: {label}.")
    checks[label] += 1


def diagnostics(db: sqlite3.Connection, groups: dict, weekdays_ref: Counter, scope: dict,
                cohort_rows: list[dict]) -> tuple[dict, Counter]:
    result = {name: [] for name in (
        "intake_months.csv", "weekday_exposure.csv", "closure_distribution.csv",
        "clock_concentration.csv", "hour_of_day.csv", "quality_months.csv",
    )}
    checks: Counter = Counter()
    month_counts = Counter()
    for (month, _), rows in groups.items():
        month_counts[month] += len(rows)
    by_window = {(r["intake_month"], r["complaint_type"], r["window_days"]): r for r in cohort_rows}
    for period, label in grid_keys(scope):
        month = period.key
        group = groups.get((month, label), [])
        predicate = (month, label)
        base = {"intake_month": month, "year": period.start.year, "month": period.start.month, "complaint_type": label}
        calendar = [period.start + timedelta(days=i) for i in range(period.calendar_days)]
        by_day = Counter(r.opened.date() for r in group)
        sql_day = {iso_timestamp_day(day): n for day, n in db.execute("""
            SELECT opened_date, COUNT(*) FROM monthly_requests
            WHERE intake_month = ? AND complaint_type = ? GROUP BY opened_date
        """, predicate)}
        count_checks(dict(by_day), sql_day, "intake_by_day", checks)
        result["intake_months.csv"].append({**base, "recorded_intake": len(group),
            "calendar_days": period.calendar_days, "intake_per_calendar_day": f"{len(group) / period.calendar_days:.6f}",
            "category_share_pct": format_pct(optional_rate(len(group), month_counts[month])),
            "days_with_no_observed_intake": sum(day not in by_day for day in calendar),
            "no_observed_intake_dates": " ".join(day.isoformat() for day in calendar if day not in by_day),
        })
        available_weekdays = Counter(day.isoweekday() for day in calendar)
        observed_weekdays = Counter(r.opened.isoweekday() for r in group)
        for weekday in range(1, 8):
            n = observed_weekdays[weekday]
            count_checks(n, weekdays_ref[month, label, weekday], "weekday_exposure", checks)
            result["weekday_exposure.csv"].append({**base, "weekday_iso": weekday,
                "calendar_occurrences": available_weekdays[weekday], "recorded_intake": n,
                "intake_per_calendar_day": f"{n / available_weekdays[weekday]:.6f}",
            })
        unknown = sum(r.close_state == "unknown" for r in group)
        reasons = Counter(r.close_reason for r in group)
        result["quality_months.csv"].append({**base,
            "rows": len(group), "blank_close_dates": sum(r.blank_close for r in group), "unknown": unknown,
            "reported_closed_status": sum(r.status == "Closed" for r in group),
            "compatible_open_status": sum(r.status in COMPATIBLE_OPEN for r in group),
            "other_status": sum(r.status != "Closed" and r.status not in COMPATIBLE_OPEN for r in group),
            "unknown_pct": format_pct(optional_rate(unknown, len(group))),
            "closed_without_date": reasons["closed_without_date"],
            "blank_unknown_status": reasons["blank_unknown_status"],
            "missing_compatible_open": reasons["blank_compatible_open"],
            "invalid_close_timestamp": reasons["invalid_close_timestamp"],
            "reversed_close_timestamp": reasons["reversed_close_timestamp"],
            "inconsistent_close_status": reasons["inconsistent_close_status"],
            "intake_clock_ambiguous": sum(r.opened_clock_kind == "ambiguous" for r in group),
            "intake_clock_nonexistent": sum(r.opened_clock_kind == "nonexistent" for r in group),
            "close_clock_ambiguous": sum(r.closed_clock_kind == "ambiguous" for r in group),
            "close_clock_nonexistent": sum(r.closed_clock_kind == "nonexistent" for r in group),
        })
        horizon = scope["distribution_days"]
        lags = sorted((r.closed.date() - r.opened.date()).days for r in group if r.closed is not None
                      and (r.closed.date() - r.opened.date()).days <= horizon)
        sql_lags = [lag for (lag,) in db.execute("""
            SELECT CAST(JULIANDAY(closed_date) - JULIANDAY(opened_date) AS INTEGER) AS lag
            FROM monthly_requests WHERE intake_month = ? AND complaint_type = ? AND close_state = 'recorded'
                AND JULIANDAY(closed_date) - JULIANDAY(opened_date) <= ? ORDER BY lag
        """, (*predicate, horizon))]
        count_checks(lags, sql_lags, "calendar_distribution", checks)
        outstanding = len(group) - unknown - len(lags)
        bands = {name: sum(lower <= lag <= upper for lag in lags) for name, lower, upper in BANDS}
        bands["days_31_to_horizon"] = sum(31 <= lag <= horizon for lag in lags)
        count_checks(sum(bands.values()), len(lags), "distribution_mass", checks)
        result["closure_distribution.csv"].append({**base, "horizon_days": horizon,
            "recorded_intake": len(group), "unknown": unknown, "known_denominator": len(group) - unknown,
            **bands, "closed_within_horizon": len(lags), "known_without_closure_at_horizon": outstanding,
            "p50_days_among_closes_within_horizon": nearest(lags, .5),
            "p90_days_among_closes_within_horizon": nearest(lags, .9),
            "p95_days_among_closes_within_horizon": nearest(lags, .95),
        })
        clock_window = scope["clock_check"]["horizon_days"]
        eligible = [(r.opened.date(), r.closed) for r in group if r.closed is not None
                    and (r.closed.date() - r.opened.date()).days <= clock_window]
        count_checks(len(eligible), by_window[month, label, clock_window]["timely"], "clock_window_population", checks)
        exact = Counter(closed.isoformat(timespec="microseconds") for _, closed in eligible)
        peaks = Counter(closed.isoformat(timespec="hours") for _, closed in eligible)
        dates = Counter(closed.date() for _, closed in eligible)
        hour_of_day = Counter(closed.hour for _, closed in eligible)
        max_hour = max(peaks.values(), default=0)
        intake_at_peak = defaultdict(set)
        for opened, closed in eligible:
            hour = closed.isoformat(timespec="hours")
            if peaks[hour] == max_hour:
                intake_at_peak[hour].add(opened)
        sql_clock = dict(db.execute("""
            SELECT closed_at, COUNT(*) FROM monthly_requests
            WHERE intake_month = ? AND complaint_type = ? AND close_state = 'recorded'
                AND JULIANDAY(closed_date) - JULIANDAY(opened_date) <= ? GROUP BY closed_at
        """, (*predicate, clock_window)))
        count_checks(dict(exact), sql_clock, "exact_clock_groups", checks)
        sql_hours: Counter = Counter()
        for stamp, n in sql_clock.items():
            sql_hours[stamp[:13]] += n
        count_checks(dict(peaks), dict(sql_hours), "clock_hours", checks)
        for hour in range(24):
            result["hour_of_day.csv"].append({**base, "close_local_hour": hour,
                                                "closures_within_horizon": hour_of_day[hour]})
        result["clock_concentration.csv"].append({**base, "horizon_days": clock_window,
            "recorded_closes": len(eligible), "distinct_exact_timestamps": len(exact),
            "closes_with_repeated_exact_timestamp": sum(n for n in exact.values() if n > 1),
            "largest_exact_group": max(exact.values(), default=0), "peak_hour_count": max_hour,
            "peak_hour_pct": format_pct(optional_rate(max_hour, len(eligible))),
            "intake_dates_in_largest_hour": max(map(len, intake_at_peak.values()), default=0),
            "peak_day_count": max(dates.values(), default=0),
            "peak_day_pct": format_pct(optional_rate(max(dates.values(), default=0), len(eligible))),
        })
    return result, checks
