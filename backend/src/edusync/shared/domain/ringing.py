"""What becomes of a notice after the phones answered. Pure: the same for a parent and for an organisation."""
from __future__ import annotations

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
