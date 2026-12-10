"""Shared monthly population and calendar definitions."""

from calendar import monthrange
from dataclasses import dataclass
from datetime import date, timedelta
import json
from pathlib import Path


@dataclass(frozen=True)
class Period:
    start: date

    @property
    def key(self) -> str:
        return self.start.isoformat()[:7]

    @property
    def calendar_days(self) -> int:
        return monthrange(self.start.year, self.start.month)[1]

    @property
    def last_day(self) -> date:
        return self.start + timedelta(days=self.calendar_days - 1)

    def cutoff(self, days: int) -> date:
        return self.last_day + timedelta(days=days)


def periods(scope: dict) -> list[Period]:
    cursor, end = (date.fromisoformat(scope[field]) for field in ("start", "end_exclusive"))
    if cursor.day != 1 or end.day != 1 or cursor >= end:
        raise ValueError("Intake scope must be a nonempty half-open range of calendar months.")
    result = []
    while cursor < end:
        period = Period(cursor)
        result.append(period)
        cursor = period.last_day + timedelta(days=1)
    return result


def source_scope(scope: dict) -> dict:
    return {key: scope[key] for key in ("dataset_id", "agency", "borough", "categories", "start", "end_exclusive")}


def read_monthly_scope(path: Path) -> dict:
    scope = json.loads(path.read_text(encoding="utf-8-sig"))
    periods(scope)
    windows = scope["followup_days"]
    if not windows or windows != sorted(set(windows)) or windows[0] <= 0:
        raise ValueError("Follow-up windows must be distinct, positive and sorted.")
    if scope["distribution_days"] < max(windows):
        raise ValueError("The distribution horizon must include every decision window.")
    return scope
