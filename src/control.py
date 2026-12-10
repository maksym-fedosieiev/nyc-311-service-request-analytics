"""Parse the source clock independently of the staging parser."""

from datetime import datetime


def parse_clock(value: str) -> datetime | None:
    """Read the stored local clock without using the staging parser or SQLite."""
    if not value or len(value) < 19 or value[10] not in (" ", "T"):
        return None
    template = "%Y-%m-%d %H:%M:%S"
    if len(value) > 19:
        template += ".%f"
    try:
        parsed = datetime.strptime(value.replace("T", " ", 1), template)
    except ValueError:
        return None
    # strptime accepts some unpadded dates. Require the fixed-width source prefix.
    return parsed if parsed.strftime("%Y-%m-%d %H:%M:%S") == value[:19].replace("T", " ", 1) else None
