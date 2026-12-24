"""The averages of a register (owner, 2026-12-24: « à la fin du mois nous faisons la moyenne de présence »). Pure rules.

presence rate = presences ÷ (pupils called × calls) × 100, one decimal. A late pupil is present. The average of the year is
computed on every call of every month: a short month does not weigh as much as a full one.
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from typing import Iterable

from edusync.modules.attendance.domain.roll import ABSENT, LATE


@dataclass(slots=True)
class Tally:
    rolls: int = 0
    called: int = 0
    absent: int = 0
    late: int = 0

    def add(self, status: str) -> None:
        self.called += 1
        self.absent += status == ABSENT
        self.late += status == LATE

    def plus(self, other: Tally) -> Tally:
        return Tally(self.rolls + other.rolls, self.called + other.called, self.absent + other.absent, self.late + other.late)

    def figures(self) -> dict:
        return {"rolls": self.rolls, "called": self.called, "present": self.called - self.absent, "absent": self.absent, "late": self.late,
                "presence_rate": rate(self.called - self.absent, self.called), "absence_rate": rate(self.absent, self.called),
                "late_rate": rate(self.late, self.called), "average_present": ratio(self.called - self.absent, self.rolls)}


def ratio(part: int, whole: int, factor: int = 1) -> float | None:
    return float((Decimal(part * factor) / whole).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)) if whole else None


def rate(part: int, whole: int) -> float | None:
    return ratio(part, whole, 100)


def together(tallies: Iterable[Tally]) -> Tally:
    out = Tally()
    for t in tallies:
        out = out.plus(t)
    return out
