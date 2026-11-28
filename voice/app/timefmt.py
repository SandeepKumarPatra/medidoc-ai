"""Date and time formatting done in code, never by the LLM (contract Section 3).

All inputs are UTC ISO strings from the backend (for example
"2026-12-02T05:00:00Z"). Output is in the clinic time zone, for example
"Wednesday 2 Dec, 10:30 AM".
"""

from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

_WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
_MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


def parse_utc(value: str) -> datetime:
    """Parse an ISO 8601 string (with Z or offset) into an aware datetime."""
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def to_clinic_time(dt: datetime, tz_name: str) -> datetime:
    """Convert an aware datetime to the clinic time zone."""
    return dt.astimezone(ZoneInfo(tz_name))


def spoken_datetime(start_time: str, tz_name: str = "Asia/Kolkata") -> str:
    """Return e.g. "Wednesday 2 Dec, 10:30 AM" for a UTC ISO start time."""
    local = to_clinic_time(parse_utc(start_time), tz_name)
    hour12 = local.hour % 12 or 12
    ampm = "AM" if local.hour < 12 else "PM"
    return (
        f"{_WEEKDAYS[local.weekday()]} {local.day} {_MONTHS[local.month - 1]}, "
        f"{hour12}:{local.minute:02d} {ampm}"
    )


def today_with_weekday(now: datetime | None = None, tz_name: str = "Asia/Kolkata") -> str:
    """Return today's date for the prompt, e.g. "Saturday 28 Nov 2026 (2026-11-28)"."""
    local = to_clinic_time(now or datetime.now(ZoneInfo("UTC")), tz_name)
    return (
        f"{_WEEKDAYS[local.weekday()]} {local.day} {_MONTHS[local.month - 1]} "
        f"{local.year} ({local.date().isoformat()})"
    )
