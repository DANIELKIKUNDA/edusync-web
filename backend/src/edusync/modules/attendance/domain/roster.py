"""Who is on the list of a class, day by day and month by month (owner, 2026-12-24). Pure rules.

Each month is closed on its own list. A pupil who left before the month is not on it any more, not even at the call. One who
leaves during the month keeps his line, marked « Abandon », is not called any more and is not counted in the average of that
month. One who arrives during the month is called from his arrival; the days before count as absences in the average, and are
left blank in the register. The months before his arrival, or before he left, never change.

A pupil who changes class did not leave the school. His old class keeps his marks for ever, and stops counting him that month;
his new class counts him for the whole month, with what his old class had noted: he was at school those days, not absent.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Iterable, Mapping

from edusync.modules.attendance.domain.averages import Tally
from edusync.modules.attendance.domain.roll import ABSENT, PRESENT

LEFT_LABELS = {"ABANDON": "Abandon", "DEATH": "Décès", "TRANSFER": "Transféré", "CLASS_CHANGE": "Changé de classe"}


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
    elsewhere: tuple[Stay, ...] = ()        # in the other classes of the school, the same year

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


def on_list(members: Iterable[Pupil], day: date) -> dict[str, Pupil]:
    return {p.student_id: p for p in members if p.present_on_list(day)}


def check_on_list(members: Iterable[Pupil], student_id: str, day: date) -> str:
    if student_id not in on_list(members, day):
        raise LookupError("Élève introuvable dans cette classe")
    return student_id


Call = tuple[date, str]                     # day, moment


def counted_marks(pupil: Pupil, calls: Iterable[Call], own: Mapping[Call, str], other: Mapping[Call, str]) -> list[str]:
    """What counts, call by call, in the class he is in at the end of the month, for a pupil who changed class.

    Its own mark; else the mark of his other class; else, in the other class with no call that day, no absence was noted;
    else he was not in the school yet: absent."""
    out = []
    for call in calls:
        day = call[0]
        noted = own.get(call) or other.get(call) or next((s for (d, _), s in other.items() if d == day), None)
        out.append(noted or (PRESENT if any(s.covers(day) for s in pupil.elsewhere) else ABSENT))
    return out


def month_tally(calls: int, counted: Iterable[tuple[int, int]]) -> Tally:
    """`counted`: (presences, times late) of each pupil counted that month. presences = pupils × calls − absences."""
    rows = list(counted)
    possible = len(rows) * calls
    return Tally(calls, possible, possible - sum(p for p, _ in rows), sum(late for _, late in rows))
