"""The figures an organisation decides with (owner, 2026-12-27: « des chiffres qui lui permettent de prendre des décisions »).

Everything starts from the classes of each school, counted exactly as the school counts them. Here they are added up by
section, by level, by option and by school, and every line keeps its detail school by school. A school whose figures are
missing is named, never counted as zero."""
from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from uuid import UUID

from edusync.modules.effectifs.domain.models import FGT
from edusync.modules.organisations.domain.members import OrganisationActor
from edusync.modules.organisations.domain.policy import HEADCOUNTS, MOVEMENTS

READ, NO_YEAR, NO_PUPILS, UNREADABLE = "READ", "NO_YEAR", "NO_PUPILS", "UNREADABLE"
WHY_MISSING = {NO_YEAR: "Aucune année scolaire en cours", NO_PUPILS: "Aucun élève inscrit cette année", UNREADABLE: "Chiffres illisibles pour le moment"}


@dataclass(frozen=True, slots=True)
class Heading:
    """What a class is counted under: a section, a level, an option."""
    code: str
    label: str
    order: int = 0


NO_LEVEL, NO_OPTION = Heading("", "Niveau non précisé par l’école", 9999), Heading("", "Sans option", 9999)


@dataclass(frozen=True, slots=True)
class ClassFigures:
    id: UUID
    label: str
    section: Heading
    level: Heading
    option: Heading
    enrolled: FGT
    abandoned: FGT
    transferred: FGT
    active: FGT
    deceased: FGT = FGT()              # never among the dropouts, nor in their rate


@dataclass(frozen=True, slots=True)
class SchoolFigures:
    id: UUID
    name: str
    place: str
    state: str
    year: str | None = None
    classes: tuple[ClassFigures, ...] = ()

    @classmethod
    def read(cls, id: UUID, name: str, place: str, year: str | None, classes: Iterable[ClassFigures]) -> "SchoolFigures":
        found = tuple(c for c in classes if c.enrolled.total)
        return cls(id, name, place, NO_YEAR if year is None else READ if found else NO_PUPILS, year, found if year else ())


@dataclass(frozen=True, slots=True)
class Line:
    """One line of a synthesis: a section, a level, an option, a school or the whole."""
    code: str
    label: str
    schools: int
    classes: int
    enrolled: FGT
    abandoned: FGT
    transferred: FGT
    active: FGT
    largest: int
    detail: tuple["Line", ...] = ()
    deceased: FGT = FGT()

    @property
    def dropout_rate(self) -> float:
        """Out of the pupils enrolled this year, those who left school."""
        return _share(self.abandoned.total, self.enrolled.total)

    @property
    def girls_share(self) -> float:
        return _share(self.active.female, self.active.total)

    @property
    def per_class(self) -> int:
        return round(self.active.total / self.classes) if self.classes else 0


def _share(part: int, whole: int) -> float:
    return round(part * 100 / whole, 1) if whole else 0.0


def _line(code: str, label: str, held: list[tuple[SchoolFigures, ClassFigures]], detail: tuple[Line, ...] = ()) -> Line:
    def total(of: Callable[[ClassFigures], FGT]) -> FGT:
        return sum((of(c) for _s, c in held), FGT())
    return Line(code, label, len({s.id for s, _c in held}), len(held), total(lambda c: c.enrolled), total(lambda c: c.abandoned),
                total(lambda c: c.transferred), total(lambda c: c.active), max((c.active.total for _s, c in held), default=0), detail, total(lambda c: c.deceased))


def _by_school(held: list[tuple[SchoolFigures, ClassFigures]]) -> tuple[Line, ...]:
    schools = {s.id: s for s, _c in held}
    lines = [_line(str(sid), s.name, [h for h in held if h[0].id == sid]) for sid, s in schools.items()]
    return tuple(sorted(lines, key=lambda x: (-x.active.total, x.label)))


@dataclass(frozen=True, slots=True)
class Synthesis:
    schools: tuple[SchoolFigures, ...]
    _held: list[tuple[SchoolFigures, ClassFigures]] = field(init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        object.__setattr__(self, "_held", [(s, c) for s in self.schools for c in s.classes])

    @property
    def total(self) -> Line:
        return _line("", "Total", self._held)

    @property
    def years(self) -> list[str]:
        """Each school keeps its own year: more than one here means the figures are not of the same year."""
        return sorted({s.year for s in self.schools if s.year}, reverse=True)

    @property
    def missing(self) -> list[SchoolFigures]:
        return [s for s in self.schools if s.state != READ]

    def by_section(self) -> list[Line]:
        return self._grouped(lambda c: c.section)

    def by_level(self) -> list[Line]:
        return self._grouped(lambda c: c.level)

    def by_option(self) -> list[Line]:
        """Nothing to say when no school has an option."""
        lines = self._grouped(lambda c: c.option)
        return lines if any(x.code for x in lines) else []

    def by_school(self) -> tuple[Line, ...]:
        return _by_school(self._held)

    def most_dropouts(self) -> list[Line]:
        """The schools that lost pupils, the greatest number first."""
        return sorted((x for x in self.by_school() if x.abandoned.total), key=lambda x: (-x.abandoned.total, -x.dropout_rate, x.label))

    def _grouped(self, heading: Callable[[ClassFigures], Heading]) -> list[Line]:
        groups: dict[str, tuple[Heading, list]] = {}
        for school, one in self._held:
            groups.setdefault(heading(one).code, (heading(one), []))[1].append((school, one))
        ordered = sorted(groups.values(), key=lambda g: (g[0].order, g[0].label))
        return [_line(h.code, h.label, held, _by_school(held)) for h, held in ordered]


@dataclass(frozen=True, slots=True)
class Sight:
    """What this person may read of the figures: the headcounts always, who left only when the policy opens it."""
    movements: bool
    dropout_alert: int

    @classmethod
    def of(cls, actor: OrganisationActor) -> "Sight":
        actor.require(HEADCOUNTS)
        return cls(MOVEMENTS in actor.sees, actor.policy.dropout_alert)

    def alarming(self, line: Line) -> bool:
        return self.movements and bool(line.abandoned.total) and line.dropout_rate >= self.dropout_alert
