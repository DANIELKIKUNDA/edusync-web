"""This year beside the year before, school by school (owner, 2026-12-27).

Three rules keep the comparison fair. Only the schools that have BOTH years are added up: a new school would otherwise look like
a growth. The dropouts of last year are those of the same day of the school year, not of the whole year: in December, a year that
is not over cannot be set against one that is. And a pupil is expected back only when the school has the next level this year: who
finished the last class of the school is not a lost pupil."""
from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal
from uuid import UUID

from edusync.modules.effectifs.domain.models import FGT
from edusync.modules.organisations.domain.figures import NO_PUPILS, NO_YEAR, READ, UNREADABLE, WHY_MISSING, Heading
from edusync.modules.organisations.domain.schooling import Offer, Schooling, SchoolOffers

NO_LAST_YEAR = "NO_LAST_YEAR"
WHY_NOT_COMPARED = {**WHY_MISSING, NO_LAST_YEAR: "Pas d’année précédente dans EduSync"}
NEXT_LEVEL = {"M1": "M2", "M2": "M3", "M3": "P1", "P1": "P2", "P2": "P3", "P3": "P4", "P4": "P5", "P5": "P6", "P6": "S7", "S7": "S8", "S8": "H1", "H1": "H2", "H2": "H3", "H3": "H4"}
_ONE_YEAR_BACK = timedelta(days=550)              # further back, a year is missing in between: it is not « last year »
SHRINKS_FROM, FEW = 10, 10                        # an alert from 10 % fewer pupils, and never for fewer than 10 of them


@dataclass(frozen=True, slots=True)
class SchoolYear:
    id: UUID
    label: str
    start: date
    end: date


def year_before(years: Iterable[SchoolYear], now: SchoolYear) -> SchoolYear | None:
    return max((y for y in years if y.id != now.id and y.start < now.start and now.start - y.start <= _ONE_YEAR_BACK), key=lambda y: y.start, default=None)


def same_day(today: date, now: SchoolYear, last: SchoolYear) -> date:
    """The day of last year that was as far from the first day of school as today is."""
    return min(last.end, last.start + (max(now.start, min(today, now.end)) - now.start))


@dataclass(frozen=True, slots=True)
class LevelCount:
    """The pupils of one level in one year. `in_both`: enrolled in this school the other year too."""
    section: Heading
    level: Heading
    enrolled: FGT
    left_by_day: int                               # dropouts until the day that is compared
    left: int                                      # dropouts of the whole year
    still: int = 0                                 # there until the end of the year
    in_both: int = 0
    still_in_both: int = 0


@dataclass(frozen=True, slots=True)
class SchoolEvolution:
    id: UUID
    name: str
    state: str
    now: SchoolYear | None = None
    last: SchoolYear | None = None
    levels: tuple[LevelCount, ...] = ()
    past: tuple[LevelCount, ...] = ()

    @classmethod
    def read(cls, id: UUID, name: str, now: SchoolYear, last: SchoolYear, levels: Iterable[LevelCount], past: Iterable[LevelCount]) -> "SchoolEvolution":
        here, before = tuple(levels), tuple(past)
        state = NO_PUPILS if not any(x.enrolled.total for x in here) else NO_LAST_YEAR if not any(x.enrolled.total for x in before) else READ
        return cls(id, name, state, now, last, here, before)

    def expected_back(self) -> list[LevelCount]:
        open_ = {x.level.code for x in self.levels}
        return [x for x in self.past if NEXT_LEVEL.get(x.level.code) in open_]


@dataclass(frozen=True, slots=True)
class Change:
    """One line: a school, a section, a level or the whole, the two years side by side."""
    code: str
    label: str
    schools: int
    enrolled: FGT
    enrolled_last: FGT
    left: int
    left_same_day: int
    left_last_year: int
    new: int
    expected: int
    back: int
    detail: tuple["Change", ...] = ()

    @property
    def difference(self) -> int:
        return self.enrolled.total - self.enrolled_last.total

    @property
    def growth(self) -> float | None:
        """None when there was nobody last year: a percentage of nothing says nothing."""
        return round(self.difference * 100 / self.enrolled_last.total, 1) if self.enrolled_last.total else None

    @property
    def shrinking(self) -> bool:
        return self.growth is not None and self.growth <= -SHRINKS_FROM and -self.difference >= FEW

    @property
    def dropout_rate(self) -> float | None:
        return _share(self.left, self.enrolled.total)

    @property
    def dropout_rate_same_day(self) -> float | None:
        return _share(self.left_same_day, self.enrolled_last.total)

    @property
    def girls_share(self) -> float | None:
        return _share(self.enrolled.female, self.enrolled.total)

    @property
    def girls_share_last(self) -> float | None:
        return _share(self.enrolled_last.female, self.enrolled_last.total)

    @property
    def not_back(self) -> int:
        return self.expected - self.back

    @property
    def back_rate(self) -> float | None:
        return _share(self.back, self.expected)


def _share(part: int, whole: int) -> float | None:
    return round(part * 100 / whole, 1) if whole else None


_Held = list[tuple[SchoolEvolution, list[LevelCount], list[LevelCount], list[LevelCount]]]     # school, this year, last year, expected back


def _change(code: str, label: str, held: _Held, detail: tuple[Change, ...] = ()) -> Change:
    here, before, due = ([x for h in held for x in h[i]] for i in (1, 2, 3))  # type: ignore[union-attr]
    return Change(code, label, len(held), sum((x.enrolled for x in here), FGT()), sum((x.enrolled for x in before), FGT()), sum(x.left_by_day for x in here), sum(x.left_by_day for x in before),
                  sum(x.left for x in before), sum(x.enrolled.total - x.in_both for x in here), sum(x.still for x in due), sum(x.still_in_both for x in due), detail)


@dataclass(frozen=True, slots=True)
class Evolution:
    schools: tuple[SchoolEvolution, ...]
    _held: _Held = field(init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        object.__setattr__(self, "_held", [(s, list(s.levels), list(s.past), s.expected_back()) for s in self.schools if s.state == READ])

    @property
    def total(self) -> Change:
        return _change("", "Total", self._held)

    @property
    def years(self) -> list[tuple[str, str]]:
        """Last year and this year, as the schools name them; more than one pair when they are not all in the same year."""
        return sorted({(s.last.label, s.now.label) for s, *_ in self._held if s.last and s.now}, reverse=True)

    @property
    def missing(self) -> list[SchoolEvolution]:
        return [s for s in self.schools if s.state != READ]

    def by_school(self) -> list[Change]:
        """The school that lost the most first: it is the one to look at."""
        return self._schools(self._held)

    def by_section(self) -> list[Change]:
        return self._grouped("section")

    def by_level(self) -> list[Change]:
        return self._grouped("level")

    @staticmethod
    def _schools(held: _Held) -> list[Change]:
        return sorted((_change(str(h[0].id), h[0].name, [h]) for h in held), key=lambda x: (x.difference, x.label))

    def _grouped(self, by: str) -> list[Change]:
        headings: dict[str, Heading] = {}
        for _s, here, before, _due in self._held:
            for x in (*here, *before):
                headings.setdefault(getattr(x, by).code, getattr(x, by))
        out = []
        for heading in sorted(headings.values(), key=lambda h: (h.order, h.label)):
            held: _Held = [(s, *([x for x in side if getattr(x, by).code == heading.code] for side in sides)) for s, *sides in self._held]  # type: ignore[misc]
            held = [h for h in held if h[1] or h[2]]
            out.append(_change(heading.code, heading.label, held, tuple(self._schools(held))))
        return out


# ------------------------------------------------------------------------------------------------------------------ the results
def proclaimed_both(id: UUID, name: str, now: Iterable[Offer], last: Iterable[Offer]) -> SchoolOffers:
    """Only the periods that the school proclaimed in both years can be compared."""
    before = {o.code: o.proclaimed for o in last}
    return SchoolOffers(id, name, READ, tuple(Offer(o.code, o.label, {c: n for c, n in o.proclaimed.items() if n and before.get(o.code, {}).get(c)}, o.rank) for o in now))


@dataclass(frozen=True, slots=True)
class RateChange:
    code: str
    label: str
    now: Decimal
    last: Decimal

    @property
    def difference(self) -> Decimal:
        return self.now - self.last


def compare_results(now: Schooling, last: Schooling) -> tuple[RateChange | None, list[RateChange]]:
    """The whole, then each school, the one that fell the most first. A school without the two rates is not compared."""
    before = {x.code: x for x in last.by_school()}
    schools = [RateChange(x.code, x.label, x.rate, before[x.code].rate) for x in now.by_school() if x.code in before and x.rate is not None and before[x.code].rate is not None]  # type: ignore[arg-type]
    whole = RateChange("", "Total", now.total.rate, last.total.rate) if schools and now.total.rate is not None and last.total.rate is not None else None
    return whole, sorted(schools, key=lambda x: (x.difference, x.label))


__all__ = ["NO_YEAR", "UNREADABLE", "Change", "Evolution", "LevelCount", "RateChange", "SchoolEvolution", "SchoolYear", "compare_results", "proclaimed_both", "same_day", "year_before"]
