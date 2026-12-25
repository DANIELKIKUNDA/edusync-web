"""What the roll call takes off the conduct (owner, 2026-12-24). Pure rules.

Nobody types it. A late counts at once. An absence counts only when three whole days of class have passed without a
justification; justified later, its points come back. A pupil sent home for unpaid fees is justified: he loses nothing. What a
member already reported by hand that day is never counted twice.
"""
from __future__ import annotations

from collections.abc import Collection, Iterable
from dataclasses import dataclass
from datetime import date, timedelta

from edusync.modules.attendance.domain.school_days import SchoolDays

ABSENCE, LATE = "ABSENCE", "LATE"
DAYS_TO_JUSTIFY = 3


@dataclass(frozen=True, slots=True)
class Missed:
    """A day where the pupil was not simply present. `absent`: absent at every call of that day."""
    student_id: str
    class_id: str
    day: date
    absent: bool
    late: bool


@dataclass(frozen=True, slots=True)
class Fact:
    student_id: str
    class_id: str
    day: date
    kind: str


def time_is_up(days: SchoolDays, day: date, today: date) -> bool:
    passed, d = 0, day + timedelta(days=1)
    while d < today and passed < DAYS_TO_JUSTIFY:
        passed += days.closed(d) is None
        d += timedelta(days=1)
    return passed >= DAYS_TO_JUSTIFY


def span(starts: Iterable[date], ends: Iterable[date], today: date) -> tuple[date, date]:
    """The days to look at: from the first period to the last, never after today."""
    return min(starts), min(today, max(ends))


def facts(days: SchoolDays, today: date, missed: Iterable[Missed], excused: Iterable[tuple[str, date, date]],
          reported: Collection[tuple[str, date, str]]) -> list[Fact]:
    """`excused`: pupil, first day, last day. `reported`: pupil, day, kind already reported by a member."""
    spans: dict[str, list[tuple[date, date]]] = {}
    for student, a, b in excused:
        spans.setdefault(student, []).append((a, b))
    out = []
    for m in missed:
        kind = ABSENCE if m.absent else LATE if m.late else None
        if kind is None or days.closed(m.day) is not None or (m.student_id, m.day, kind) in reported:
            continue
        if any(a <= m.day <= b for a, b in spans.get(m.student_id, ())):
            continue
        if kind == LATE or time_is_up(days, m.day, today):
            out.append(Fact(m.student_id, m.class_id, m.day, kind))
    return out
