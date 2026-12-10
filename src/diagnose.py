"""Calculate comparable rates and evaluate the review threshold."""

import csv
from fractions import Fraction
from pathlib import Path


NO_ESCALATION = "valid_no_escalation"
INSUFFICIENT = "insufficient_eligible_observations"
INCONCLUSIVE = "inconclusive_evidence"
DATA_FAILURE = "data_quality_failure"
REVIEW_SIGNAL = "supported_review_signal"


class DataQualityFailure(ValueError):
    """A reconciled analytical source is missing, stale, or inconsistent."""


def table(path: Path) -> list[dict]:
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def rate(numerator: int, denominator: int) -> Fraction:
    if denominator <= 0:
        raise ValueError("The diagnostic comparison needs nonempty eligible cohorts.")
    return Fraction(numerator * 100, denominator)


def optional_rate(numerator: int, denominator: int) -> Fraction | None:
    return rate(numerator, denominator) if denominator > 0 else None


def format_pct(value: Fraction | None) -> str:
    return f"{float(value):.6f}" if value is not None else ""


def difference(later: Fraction | None, earlier: Fraction | None) -> Fraction | None:
    return later - earlier if later is not None and earlier is not None else None


def group_state(eligible: bool, low_delta: Fraction | None, high_delta: Fraction | None,
                threshold: int) -> str:
    if not eligible:
        return INSUFFICIENT
    if low_delta is None or high_delta is None:
        return INCONCLUSIVE
    if high_delta <= -threshold:
        return REVIEW_SIGNAL
    if low_delta <= -threshold:
        return INCONCLUSIVE
    return NO_ESCALATION
