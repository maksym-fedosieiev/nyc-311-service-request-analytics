"""Read the source projection and classify recorded closure states."""
import csv
from datetime import datetime
from io import StringIO
import re


FIELDS = ("unique_key", "created_date", "closed_date", "agency", "complaint_type", "borough", "status")
COMPATIBLE_OPEN = frozenset(("Open", "Assigned", "In Progress", "Pending"))
LOCAL_TIMESTAMP = re.compile(r"\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?", re.ASCII)


def local_timestamp(value: str) -> datetime | None:
    if not LOCAL_TIMESTAMP.fullmatch(value):
        return None
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        return None


def classify_close(raw_close: str, status: str, opened: datetime | None,
                   closed: datetime | None) -> tuple[str, str]:
    if not raw_close:
        if status in COMPATIBLE_OPEN:
            return "no_recorded_close", "blank_compatible_open"
        return "unknown", "closed_without_date" if status == "Closed" else "blank_unknown_status"
    if closed is None:
        return "unknown", "invalid_close_timestamp"
    if opened is None or closed < opened:
        return "unknown", "reversed_close_timestamp" if opened else "unverified_intake"
    if status != "Closed":
        return "unknown", "inconsistent_close_status"
    return "recorded", "consistent_recorded_close"


def projection_rows(blob: bytes) -> list[list[str]]:
    reader = csv.reader(StringIO(blob.decode("utf-8-sig"), newline=""), strict=True)
    if tuple(next(reader, ())) != FIELDS:
        raise ValueError("The received projection must have exactly the seven approved fields.")
    rows = list(reader)
    if any(len(row) != len(FIELDS) for row in rows):
        raise ValueError("A request row has a malformed field count.")
    return rows
