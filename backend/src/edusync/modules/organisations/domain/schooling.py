"""The results of the schools of an organisation (owner, 2026-12-27: « par section … par option », « au niveau de l'organisation »).

One section and one column at a time, as in a palmarès: the primary of every school together, never the primary with the
secondary. The rules of a school's palmarès are not written again here: each school brings its own `Section`, and this adds them
up. Schools are compared on the same column only. A school of that section with nothing proclaimed is named, never counted as zero."""
from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from decimal import Decimal
from uuid import UUID

from edusync.modules.organisations.domain.figures import UNREADABLE
from edusync.modules.organisations.domain.members import OrganisationActor
from edusync.modules.organisations.domain.policy import PUPIL_NAMES, RESULTS
from edusync.modules.pedagogy.domain import honours as hn
from edusync.modules.pedagogy.domain.results import LABELS, STRUCTURES, percent

READ, NO_YEAR, NO_PEDAGOGY, NOTHING_READ = "READ", "NO_YEAR", "NO_PEDAGOGY", "NOTHING_READ"
WHY_NO_RESULTS = {NO_YEAR: "Aucune année scolaire en cours", NO_PEDAGOGY: "Cette école n’a pas la partie Pédagogie d’EduSync",
                  NOTHING_READ: "Résultats pas encore proclamés", UNREADABLE: "Résultats illisibles pour le moment"}
BEST = 10
_ORDER = {column: i for i, column in enumerate(c for c, _s in (*STRUCTURES["TRIMESTRIEL"][:-1], *STRUCTURES["SEMESTRIEL"]))}


@dataclass(frozen=True, slots=True)
class Offer:
    """What one school has already proclaimed in one section: column → number of classes."""
    code: str
    label: str                           # the official one: each school writes its own differently
    proclaimed: dict[str, int]
    rank: int = 0


@dataclass(frozen=True, slots=True)
class SchoolOffers:
    id: UUID
    name: str
    state: str
    offers: tuple[Offer, ...] = ()


@dataclass(frozen=True, slots=True)
class Choice:
    code: str
    label: str
    columns: tuple[str, ...]             # only those that somebody proclaimed: nothing opens on an empty page
    usual: str | None

    def column(self, wanted: str | None) -> str | None:
        return wanted if wanted in self.columns else self.usual


def choices(schools: Iterable[SchoolOffers]) -> list[Choice]:
    """The sections with marks, in the official order. The usual column is the one that most schools proclaimed, the latest first:
    a school ahead of the others would otherwise be alone on the page."""
    labels: dict[str, str] = {}
    counts: dict[str, dict[str, int]] = {}
    for offer in sorted((o for s in schools for o in s.offers if not hn.without_marks(o.code)), key=lambda o: (o.rank, o.label)):
        labels.setdefault(offer.code, offer.label)
        held = counts.setdefault(offer.code, {})
        for column, classes in offer.proclaimed.items():
            if classes:
                held[column] = held.get(column, 0) + 1
    return [Choice(code, label, tuple(sorted(counts[code], key=_ORDER.__getitem__)), max(counts[code], key=lambda c: (counts[code][c], _ORDER[c]), default=None))
            for code, label in labels.items()]


def column_label(column: str) -> str:
    return LABELS[column]


@dataclass(frozen=True, slots=True)
class SchoolSection:
    """One school in the chosen section and column. `section` is None when the school could not be asked."""
    id: UUID
    name: str
    state: str
    section: hn.Section | None = None

    @classmethod
    def read(cls, id: UUID, name: str, section: hn.Section) -> "SchoolSection":
        return cls(id, name, READ if section.ready else NOTHING_READ, section)


@dataclass(frozen=True, slots=True)
class ResultLine:
    code: str
    label: str
    schools: int
    classes: int
    waiting_classes: int                 # not proclaimed yet: the rate is not the last word
    taking_part: int
    passed: int
    detail: tuple["ResultLine", ...] = ()

    @property
    def rate(self) -> Decimal | None:
        return percent(self.passed, self.taking_part)


@dataclass(frozen=True, slots=True)
class Laureate:
    place: int
    school_id: UUID
    school: str
    class_label: str
    pupil: hn.Pupil


_Held = list[tuple[SchoolSection, hn.ClassRoll]]


def _line(code: str, label: str, held: _Held, detail: tuple[ResultLine, ...] = ()) -> ResultLine:
    ready = [(s, c) for s, c in held if c.state == hn.READY]
    counts = hn.tally(c for _s, c in ready)
    return ResultLine(code, label, len({s.id for s, _c in ready}), len(ready), sum(c.state in (hn.NOT_PROCLAIMED, hn.NO_PROGRAMME) for _s, c in held), counts["taking_part"]["total"],
                      counts["passed"]["total"] + counts["passed_after"]["total"], detail)


def _ranked(lines: Iterable[ResultLine]) -> tuple[ResultLine, ...]:
    return tuple(sorted((x for x in lines if x.taking_part), key=lambda x: (-(x.rate or 0), x.label)))


@dataclass(frozen=True, slots=True)
class Schooling:
    schools: tuple[SchoolSection, ...]
    _held: _Held = field(init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        object.__setattr__(self, "_held", [(s, c) for s in self.schools if s.state == READ and s.section for c in s.section.classes])

    @property
    def total(self) -> ResultLine:
        return _line("", "Total", self._held)

    @property
    def missing(self) -> list[SchoolSection]:
        return [s for s in self.schools if s.state != READ]

    def by_school(self) -> tuple[ResultLine, ...]:
        return self._schools(self._held)

    def by_level(self) -> list[ResultLine]:
        """In the order of the school, not of the rate: a 1st year is not compared with a 6th."""
        return self._grouped(lambda c: c.level)

    def by_option(self) -> list[ResultLine]:
        lines = self._grouped(lambda c: c.group)
        return sorted(lines, key=lambda x: (-(x.rate or 0), x.label)) if len(lines) > 1 else []

    def by_class(self) -> tuple[ResultLine, ...]:
        return tuple(_line(c.id, c.label, [(s, c)]) for s, c in self._held)

    def best(self) -> list[Laureate]:
        return self._best(self._held)

    def best_by_option(self) -> list[tuple[str, list[Laureate]]]:
        groups: dict[str, _Held] = {}
        for s, c in self._held:
            groups.setdefault(c.group, []).append((s, c))
        return [(g, found) for g, held in groups.items() if (found := self._best(held))] if len(groups) > 1 else []

    @staticmethod
    def _best(held: _Held) -> list[Laureate]:
        """The same rule as in one school: who succeeded at once, in percentage, equals together."""
        home = {p.student_id: s for s, c in held for p in c.pupils}
        return [Laureate(x.place, home[x.pupil.student_id].id, home[x.pupil.student_id].name, x.class_label, x.pupil) for x in hn.best((c for _s, c in held if c.state == hn.READY), BEST)]

    @staticmethod
    def _schools(held: _Held) -> tuple[ResultLine, ...]:
        names = {s.id: s.name for s, _c in held}
        return _ranked(_line(str(id), name, [h for h in held if h[0].id == id]) for id, name in names.items())

    def _grouped(self, heading: Callable[[hn.ClassRoll], str]) -> list[ResultLine]:
        groups: dict[str, _Held] = {}
        for s, c in self._held:
            groups.setdefault(heading(c), []).append((s, c))
        return [line for label, held in groups.items() if (line := _line(label, label or "Niveau non précisé par l’école", held, self._schools(held))).taking_part]


@dataclass(frozen=True, slots=True)
class ResultSight:
    """The rates when the policy opens the results; the best pupils only when it opens the names too."""
    names: bool

    @classmethod
    def of(cls, actor: OrganisationActor) -> "ResultSight":
        actor.require(RESULTS)
        return cls(PUPIL_NAMES in actor.sees)
