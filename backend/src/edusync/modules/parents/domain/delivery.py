"""When a notice is told, and what becomes of it after the phones answered. Pure."""
from __future__ import annotations

from datetime import timedelta

# source → how long to wait before telling: a mistake of the roll call or of the proclamation can be corrected first
WAITING = {"PAYMENTS": timedelta(0), "REVERSALS": timedelta(0), "ABSENCES": timedelta(minutes=10), "RESULTS": timedelta(minutes=10)}
OVERLAP = timedelta(minutes=15)          # a long transaction may appear late: read again a little, the same fact is written once
MOST_ATTEMPTS = 5


def verdict(outcomes: list[str], attempts: int) -> tuple[str, int | None]:
    """(state, seconds before trying again). One phone that rang is enough; each new try waits four times longer."""
    if not outcomes:
        return "NO_DEVICE", None
    if "SENT" in outcomes:
        return "SENT", None
    if "RETRYABLE" in outcomes and attempts + 1 < MOST_ATTEMPTS:
        return "WAITING", 60 * 4 ** attempts
    return "FAILED", None
