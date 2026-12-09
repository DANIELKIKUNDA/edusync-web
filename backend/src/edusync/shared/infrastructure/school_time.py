"""School wall-clock time (owner, 2026-12-06: « l'heure du rapport est l'heure universelle, pas l'heure de Lubumbashi »).

The database returns timestamps in its own session zone (UTC in production) and the server clock is UTC: every time
PRINTED on a document (receipt, cash journal, report, export, « Édité le ») goes through here and is shown in the
school's zone. Africa/Lubumbashi = UTC+2, no daylight saving.
"""
from __future__ import annotations

from datetime import datetime, timezone
from zoneinfo import ZoneInfo

SCHOOL_ZONE = ZoneInfo("Africa/Lubumbashi")


def school_now() -> datetime:
    return datetime.now(SCHOOL_ZONE)


def school_time(value) -> datetime | None:
    """An aware datetime (or its ISO text) in the school's zone. A naive value is already local wall-clock time
    (SQL « … AT TIME ZONE 'Africa/Lubumbashi' ») and is kept as is."""
    if value is None or value == "":
        return None
    if isinstance(value, str):
        try:
            value = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
        except ValueError:
            return None
    if not isinstance(value, datetime):
        return None
    return value.astimezone(SCHOOL_ZONE) if value.tzinfo else value


def school_fmt(value, fmt: str = "%H:%M", default: str = "") -> str:
    t = school_time(value)
    return t.strftime(fmt) if t else default
