"""The report of the direction on a day, a week or a month: who was absent, who was late, what is not justified. Pure rules."""
from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import date

from edusync.modules.attendance.domain.averages import Tally
from edusync.modules.attendance.domain.roll import ABSENT, LATE, Mark, Roll
from edusync.modules.attendance.domain.school_days import ENTRY, AttendanceError

LONGEST = 31                 # days


def check_span(since: date, until: date) -> None:
    if not 0 <= (until - since).days <= LONGEST:
        raise AttendanceError("Choisissez un jour, une semaine ou un mois.")


@dataclass(slots=True)
class Missing:
    """A pupil who was not simply present. Absent at the exit only: he left early, unless the day is already an absence."""
    student_id: str
    name: str
    absent: set[date] = field(default_factory=set)
    late: set[date] = field(default_factory=set)
    left_early: set[date] = field(default_factory=set)
    justified: dict[date, str] = field(default_factory=dict)

    def add(self, moment: str, status: str, day: date) -> None:
        (self.late if status == LATE else self.absent if moment == ENTRY else self.left_early).add(day)

    def justify(self, reasons: Mapping[tuple[str, date], str]) -> None:
        self.justified = {d: reasons[self.student_id, d] for d in sorted(self.absent | self.left_early) if (self.student_id, d) in reasons}
        self.left_early -= self.absent

    @property
    def unjustified(self) -> int:
        return len(self.absent | self.left_early) - len(self.justified)


@dataclass(slots=True)
class ClassReport:
    tally: Tally = field(default_factory=Tally)
    pupils: list[Missing] = field(default_factory=list)

    @property
    def unjustified(self) -> int:
        return sum(p.unjustified for p in self.pupils)

    def worst_first(self) -> tuple[float, float]:
        f = self.tally.figures()
        return -(f["absence_rate"] or 0), -(f["late_rate"] or 0)


def by_class(rolls: Iterable[Roll], marks: Iterable[Mark]) -> dict[str, ClassReport]:
    of_roll = {r.id: r for r in rolls}
    out: dict[str, ClassReport] = {}
    people: dict[tuple[str, str], Missing] = {}
    for r in of_roll.values():
        out.setdefault(r.class_id, ClassReport()).tally.rolls += 1
    for m in marks:
        roll = of_roll[m.roll_id]
        report = out[roll.class_id]
        report.tally.add(m.status)
        if m.status in (ABSENT, LATE):
            key = roll.class_id, m.student_id
            if key not in people:
                people[key] = Missing(m.student_id, m.name)
                report.pupils.append(people[key])
            people[key].add(roll.moment, m.status, roll.day)
    for report in out.values():
        report.pupils.sort(key=lambda p: p.name)
    return out
