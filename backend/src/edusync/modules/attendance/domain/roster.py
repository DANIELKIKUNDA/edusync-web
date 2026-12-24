"""Who is on the list of a class, day by day and month by month (owner, 2026-12-24). Pure rules.

Each month is closed on its own list. A pupil who left before the month is not on it any more, not even at the call. One who
leaves during the month keeps his line, marked « Abandon », is not called any more and is not counted in the average of that
month. One who arrives during the month is called from his arrival; the days before count as absences in the average, and are
left blank in the register. The months before his arrival, or before he left, never change.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Iterable

from edusync.modules.attendance.domain.averages import Tally

LEFT_LABELS = {"ABANDON": "Abandon", "TRANSFER": "Transféré", "CLASS_CHANGE": "Changé de classe"}


@dataclass(frozen=True, slots=True)
class Stay:
    """From `start`, until the day he is no longer there."""
    start: date
    end: date | None = None
    why: str = ""

    def covers(self, day: date) -> bool:
        return self.start <= day and (self.end is None or day < self.end)


@dataclass(frozen=True, slots=True)
class Line:
    """A pupil in the register of one month."""
    arrived: date | None         # during the month
    left: date | None            # during the month
    why: str

    @property
    def counted(self) -> bool:
        return self.left is None


@dataclass(frozen=True, slots=True)
class Pupil:
    student_id: str
    name: str
    gender: str | None
    stays: tuple[Stay, ...]

    def present_on_list(self, day: date) -> bool:
        return any(s.covers(day) for s in self.stays)

    def line(self, first: date, last: date) -> Line | None:
        """His line in the register of this month; None when he is not of that month."""
        here = sorted((s for s in self.stays if s.start <= last and (s.end is None or s.end > max(first, s.start))), key=lambda s: s.start)
        if not here:
            return None
        end = here[-1].end
        left = end if end is not None and end <= last else None
        return Line(here[0].start if here[0].start > first else None, left, LEFT_LABELS.get(here[-1].why, "Parti") if left else "")


def month_tally(calls: int, counted: Iterable[tuple[int, int]]) -> Tally:
    """`counted`: (presences, times late) of each pupil counted that month. presences = pupils × calls − absences."""
    rows = list(counted)
    possible = len(rows) * calls
    return Tally(calls, possible, possible - sum(p for p, _ in rows), sum(late for _, late in rows))
