"""The calls of the schools of an organisation, one month at a time (owner, 2026-12-27: « enrichir plus le niveau organisationnel »).

Counted as each school's own report counts them: only the days of class, only the calls that were made — a call nobody made is
said, never taken for presences. Schools of different sizes are compared by their absences on 100 pupils called; the average
of a register, a number of pupils, stays in the school. No pupil is named here."""
from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import date
from uuid import UUID

from edusync.modules.attendance.domain.averages import Tally, rate, together
from edusync.modules.attendance.domain.school_days import month_of
from edusync.modules.organisations.domain.figures import NO_YEAR, READ, UNREADABLE, Heading
from edusync.modules.organisations.domain.signals import ABSENCE_URGENT, MANY_MARKS
from edusync.shared.domain.errors import RuleViolation

NO_PEDAGOGY, NO_CLASS, NO_CALL = "NO_PEDAGOGY", "NO_CLASS", "NO_CALL"
WHY_NO_CALLS = {NO_YEAR: "Aucune année scolaire en cours", NO_PEDAGOGY: "Cette école n’a pas la partie Pédagogie d’EduSync", NO_CLASS: "Aucun jour de classe ce mois",
                NO_CALL: "Aucun appel fait dans EduSync ce mois", UNREADABLE: "Appels illisibles pour le moment"}


@dataclass(frozen=True, slots=True)
class Month:
    first: date
    last: date                           # never after today: a call to come is not a missing call

    @classmethod
    def of(cls, wanted: str | None, today: date) -> "Month":
        first, last = month_of(date(int(wanted[:4]), int(wanted[5:]), 1) if wanted else today)
        if first > today:
            raise RuleViolation("Ce mois n’est pas encore commencé.", 422)
        return cls(first, min(last, today))

    @property
    def code(self) -> str:
        return self.first.strftime("%Y-%m")


def months_since(starts: Iterable[date], today: date) -> list[str]:
    """From the first month of the oldest school year to this one, the latest first."""
    first, out = min(starts, default=today).replace(day=1), []
    day = today.replace(day=1)
    while day >= first:
        out.append(day.strftime("%Y-%m"))
        day = day.replace(year=day.year - 1, month=12) if day.month == 1 else day.replace(month=day.month - 1)
    return out


@dataclass(frozen=True, slots=True)
class ClassCalls:
    id: UUID
    label: str
    section: Heading
    level: Heading
    tally: Tally
    missing: int
    unjustified: int


@dataclass(frozen=True, slots=True)
class SchoolCalls:
    id: UUID
    name: str
    state: str
    year_start: date | None = None
    classes: tuple[ClassCalls, ...] = ()

    @classmethod
    def read(cls, id: UUID, name: str, year_start: date, open_days: int, classes: Iterable[ClassCalls]) -> "SchoolCalls":
        held = tuple(classes)
        return cls(id, name, READ if any(c.tally.rolls for c in held) else NO_CALL if open_days else NO_CLASS, year_start, held)


@dataclass(frozen=True, slots=True)
class CallLine:
    code: str
    label: str
    tally: Tally
    missing: int
    unjustified: int
    detail: tuple["CallLine", ...] = ()

    @property
    def absence_rate(self) -> float | None:
        return rate(self.tally.absent, self.tally.called)

    @property
    def late_rate(self) -> float | None:
        return rate(self.tally.late, self.tally.called)

    @property
    def expected(self) -> int:
        return self.tally.rolls + self.missing

    @property
    def alarming(self) -> bool:
        """The same threshold as the alert of the morning, and enough pupils called for the rate to mean something."""
        return self.tally.called >= MANY_MARKS and (self.absence_rate or 0) >= ABSENCE_URGENT


_Held = list[tuple[SchoolCalls, ClassCalls]]


def _line(code: str, label: str, held: _Held, detail: tuple[CallLine, ...] = ()) -> CallLine:
    return CallLine(code, label, together(c.tally for _s, c in held), sum(c.missing for _s, c in held), sum(c.unjustified for _s, c in held), detail)


def _worst_first(lines: Iterable[CallLine]) -> tuple[CallLine, ...]:
    return tuple(sorted(lines, key=lambda x: (x.absence_rate is None, -(x.absence_rate or 0), x.label)))


def _by_school(held: _Held) -> tuple[CallLine, ...]:
    names = {s.id: s.name for s, _c in held}
    return _worst_first(_line(str(id), name, [h for h in held if h[0].id == id]) for id, name in names.items())


@dataclass(frozen=True, slots=True)
class Attendance:
    """A school where nobody called this month is named: its missing calls are not in the totals, it may use a paper register."""
    schools: tuple[SchoolCalls, ...]
    _held: _Held = field(init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        object.__setattr__(self, "_held", [(s, c) for s in self.schools if s.state == READ for c in s.classes])

    @property
    def total(self) -> CallLine:
        return _line("", "Total", self._held)

    @property
    def missing(self) -> list[SchoolCalls]:
        return [s for s in self.schools if s.state != READ]

    @property
    def year_starts(self) -> list[date]:
        return [s.year_start for s in self.schools if s.year_start]

    def by_school(self) -> tuple[CallLine, ...]:
        return _by_school(self._held)

    def by_section(self) -> list[CallLine]:
        return self._grouped(lambda c: c.section)

    def by_level(self) -> list[CallLine]:
        return self._grouped(lambda c: c.level)

    def by_class(self) -> tuple[CallLine, ...]:
        return _worst_first(_line(str(c.id), c.label, [(s, c)]) for s, c in self._held)

    def _grouped(self, heading: Callable[[ClassCalls], Heading]) -> list[CallLine]:
        groups: dict[str, tuple[Heading, _Held]] = {}
        for s, c in self._held:
            groups.setdefault(heading(c).code, (heading(c), []))[1].append((s, c))
        return [_line(h.code, h.label, held, _by_school(held)) for h, held in sorted(groups.values(), key=lambda g: (g[0].order, g[0].label))]
