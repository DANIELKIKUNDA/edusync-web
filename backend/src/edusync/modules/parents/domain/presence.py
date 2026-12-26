"""The days a child was not simply present, as his parent reads them. Pure."""
from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import date

ABSENT, LATE = "ABSENT", "LATE"


@dataclass(frozen=True, slots=True)
class Missed:
    day: date
    kind: str                        # ABSENT | LATE
    reason: str | None               # None = not justified yet


def presence(missed: list[Missed], days_called: int) -> dict:
    absent = [m for m in missed if m.kind == ABSENT]
    return {"days_called": days_called, "absent": len(absent), "unjustified": sum(1 for m in absent if m.reason is None),
            "late": len(missed) - len(absent), "days": [asdict(m) for m in missed]}
