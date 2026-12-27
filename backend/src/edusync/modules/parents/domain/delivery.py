"""When a notice is told. Pure."""
from __future__ import annotations

from datetime import timedelta

from edusync.shared.domain.ringing import MOST_ATTEMPTS, verdict

__all__ = ["MOST_ATTEMPTS", "OVERLAP", "WAITING", "verdict"]

# source → how long to wait before telling: a mistake of the roll call or of the proclamation can be corrected first
WAITING = {"PAYMENTS": timedelta(0), "REVERSALS": timedelta(0), "ABSENCES": timedelta(minutes=10), "RESULTS": timedelta(minutes=10)}
OVERLAP = timedelta(minutes=15)          # a long transaction may appear late: read again a little, the same fact is written once
