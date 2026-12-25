"""The averages of a register, the way schools of the DRC compute them (owner, 2026-12-24). Pure rules.

presences = pupils × days of class − absences      average = presences ÷ days, rounded: how many pupils came each day
since the start of the year = all the presences ÷ all the days: a short month does not weigh as much as a full one.
Only the days whose call was made count: a forgotten call is no presence. A class called twice a day (entry, exit) counts calls
instead of days, which gives the same average. A late pupil is present. The rates in % serve the daily and weekly report.
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from typing import Iterable

from edusync.modules.attendance.domain.roll import ABSENT, LATE, Mark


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
                "late_rate": rate(self.late, self.called), "average": whole(self.called - self.absent, self.rolls), "average_enrolled": whole(self.called, self.rolls)}


def tally_by_roll(roll_ids: Iterable[str], marks: Iterable[Mark]) -> dict[str, Tally]:
    out = {i: Tally(rolls=1) for i in roll_ids}
    for m in marks:
        out[m.roll_id].add(m.status)
    return out


def whole(part: int, count: int) -> int | None:
    """Rounded to a number of pupils, a half upwards."""
    return int((Decimal(part) / count).quantize(Decimal("1"), rounding=ROUND_HALF_UP)) if count else None


def rate(part: int, total: int) -> float | None:
    return float((Decimal(part * 100) / total).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)) if total else None


def together(tallies: Iterable[Tally]) -> Tally:
    out = Tally()
    for t in tallies:
        out = out.plus(t)
    return out
