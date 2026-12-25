"""The register of a month: a line per pupil, the averages of the month and since the start of the year. Pure rules.

How a pupil who arrived, left or changed class is counted: see `roster`. How an average is computed: see `averages`."""
from __future__ import annotations

from collections import defaultdict
from collections.abc import Collection, Iterable, Mapping
from dataclasses import dataclass
from datetime import date

from edusync.modules.attendance.domain.averages import Tally
from edusync.modules.attendance.domain.roll import ABSENT, LATE, PRESENT, Roll
from edusync.modules.attendance.domain.roster import Call, Line, Pupil, counted_marks, month_tally
from edusync.modules.attendance.domain.school_days import month_of

JUSTIFIED = "JUSTIFIED"
Moves = Mapping[str, tuple[Mapping[Call, str], Mapping[Call, str]]]          # pupil who changed class → his marks here, his marks elsewhere


@dataclass(frozen=True, slots=True)
class PupilLine:
    pupil: Pupil
    line: Line
    marks: list[str | None]
    tally: Tally
    before_arrival: int                  # calls of the month made before he came, counted as absences

    @property
    def from_class(self) -> bool:
        return self.line.arrived is not None and any(s.end == self.line.arrived for s in self.pupil.elsewhere)


@dataclass(frozen=True, slots=True)
class MonthRow:
    month: str                           # YYYY-MM
    tally: Tally
    since_start: Tally


def moves_of(members: Iterable[Pupil], class_id: str, marks: Iterable[tuple[str, str, Call, str]]) -> Moves:
    """`marks`: pupil, class, call, status — of the pupils who changed class."""
    out: dict[str, tuple[dict, dict]] = {p.student_id: ({}, {}) for p in members if p.elsewhere}
    for student, where, call, status in marks:
        out[student][0 if where == class_id else 1][call] = status
    return out


def lines_of(members: Iterable[Pupil], rolls: list[Roll], marks: Mapping[tuple[str, str], str], justified: Collection[tuple[str, date]],
             moves: Moves, first: date, last: date) -> list[PupilLine]:
    """`rolls`: the calls of the month. `marks`: (pupil, roll) → status. In the register a justified absence reads differently;
    the averages do not change."""
    out = []
    for p in members:
        line = p.line(first, last)
        if line is None:
            continue
        shown: list[str | None] = []
        for r in rolls:
            mark = marks.get((p.student_id, r.id)) if line.left is None or r.day < line.left else None
            shown.append(JUSTIFIED if mark == ABSENT and (p.student_id, r.day) in justified else mark)
        present, late, before = sum(1 for m in shown if m in (PRESENT, LATE)), shown.count(LATE), 0
        if line.counted and p.student_id in moves:
            counted = counted_marks(p, [(r.day, r.moment) for r in rolls], *moves[p.student_id])
            present, late = _present_and_late(counted)
        elif line.counted and line.arrived:
            before = sum(1 for r in rolls if r.day < line.arrived)
        out.append(PupilLine(p, line, shown, month_tally(len(rolls), [(present, late)]) if line.counted else Tally(), before))
    return out


def months_of(members: list[Pupil], calls: Iterable[Roll], presences: Mapping[tuple[str, str], tuple[int, int]], moves: Moves) -> list[MonthRow]:
    """Each month on its own list of pupils. `presences`: (month, pupil) → times present, times late."""
    per_month: dict[str, list[Call]] = defaultdict(list)
    for r in calls:
        per_month[r.day.strftime("%Y-%m")].append((r.day, r.moment))
    seen = dict(presences)
    for p in members:
        if p.student_id in moves:
            for k, of_month in per_month.items():
                seen[k, p.student_id] = _present_and_late(counted_marks(p, of_month, *moves[p.student_id]))
    rows, so_far = [], Tally()
    for k in sorted(per_month):
        first, last = month_of(per_month[k][0][0])
        counted = [p for p in members if (line := p.line(first, last)) and line.counted]
        tally = month_tally(len(per_month[k]), (seen.get((k, p.student_id), (0, 0)) for p in counted))
        so_far = so_far.plus(tally)
        rows.append(MonthRow(k, tally, so_far))
    return rows


def since_start(rows: list[MonthRow], month: str) -> Tally:
    """Up to this month."""
    return next((r.since_start for r in reversed(rows) if r.month <= month), Tally())


def _present_and_late(counted: list[str]) -> tuple[int, int]:
    return len(counted) - counted.count(ABSENT), counted.count(LATE)
