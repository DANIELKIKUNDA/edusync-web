"""What each school still has to do in EduSync, and how many of its pupils are in danger (owner, 2026-12-27).

Work: only what the school itself does — the calls, the proclaimed lists, the titulars, the pupils' files. A period is asked for
some days after its end, never before; a school in holidays owes no call. It is a list of things to finish, not a mark given to a school.

Danger: two signs together, long absences and a failed last list. The absences are read with the very rules of « Élèves à suivre »
in the school, so a day sent home for unpaid fees never counts. Counted here, named only inside the school."""
from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, timedelta
from uuid import UUID

from edusync.modules.attendance.domain.school_days import SchoolDays
from edusync.modules.attendance.domain.watch import history_of, look
from edusync.modules.organisations.domain.figures import NO_PUPILS, NO_YEAR, READ, WHY_MISSING
from edusync.modules.organisations.domain.policy import ATTENDANCE, HEADCOUNTS, RESULTS
from edusync.modules.organisations.domain.signals import last_school_days

CALLS, PROCLAIMED, TITULARS, PHONES, BIRTHS, LEVELS = "CALLS", "PROCLAIMED", "TITULARS", "PHONES", "BIRTHS", "LEVELS"
SUBJECT_OF = {CALLS: ATTENDANCE, PROCLAIMED: RESULTS, TITULARS: ATTENDANCE, PHONES: HEADCOUNTS, BIRTHS: HEADCOUNTS, LEVELS: HEADCOUNTS}
TITLES = {CALLS: "Appels des derniers jours de classe", PROCLAIMED: "Résultats proclamés", TITULARS: "Classes avec un titulaire", PHONES: "Élèves avec un numéro de la famille",
          BIRTHS: "Élèves avec une date de naissance", LEVELS: "Classes avec leur niveau"}
DAYS_TO_PROCLAIM = 10
_LONG_ABSENCES = frozenset({"IN_A_ROW", "UNJUSTIFIED", "OFTEN"})      # a pupil who is only late is not in danger


@dataclass(frozen=True, slots=True)
class Period:
    """A period of a validated calendar."""
    structure: str                        # trimesters or semesters: each has its own calendar
    code: str
    label: str
    ends_on: date

    def answered_by(self, columns: frozenset[str]) -> bool:
        """After an exam, many schools read out the total of the term rather than the exam alone."""
        term = f"TOT_{self.structure[0]}{self.code[2:]}" if self.code.startswith("EX") else None
        return self.code in columns or term in columns or (term is not None and "TG" in columns)


@dataclass(frozen=True, slots=True)
class Room:
    """A class with pupils. `structure`: None when it has no marks, or no link with the official programme yet."""
    level: bool
    titular: bool
    structure: str | None = None
    proclaimed: frozenset[str] = frozenset()


@dataclass(frozen=True, slots=True)
class PupilFacts:
    """No name. `failed`: his last proclaimed list; None when none was read out for him."""
    called: tuple[tuple[date, bool, bool], ...] = ()
    excused: tuple[tuple[date, date, str], ...] = ()
    failed: bool | None = None


@dataclass(frozen=True, slots=True)
class Task:
    code: str
    label: str
    done: int
    total: int

    @property
    def left(self) -> int:
        return max(0, self.total - self.done)

    @property
    def share(self) -> int:
        """Rounded down: 100 % only when everything is done."""
        return min(self.done, self.total) * 100 // self.total if self.total else 100


@dataclass(frozen=True, slots=True)
class SchoolWork:
    """What one school did. The adapter counts, this decides what is asked."""
    id: UUID
    name: str
    state: str
    last_use: date | None = None
    pupils: int = 0
    with_phone: int = 0
    with_birth: int = 0
    rooms: tuple[Room, ...] = ()
    calls: int = 0
    days: SchoolDays | None = None
    periods: tuple[Period, ...] = ()
    facts: tuple[PupilFacts, ...] = ()

    def tasks(self, sees: frozenset[str], today: date) -> list[Task]:
        if self.state != READ:
            return []
        found = [Task(PHONES, TITLES[PHONES], self.with_phone, self.pupils), Task(BIRTHS, TITLES[BIRTHS], self.with_birth, self.pupils), Task(LEVELS, TITLES[LEVELS], sum(r.level for r in self.rooms), len(self.rooms)),
                 Task(TITULARS, TITLES[TITULARS], sum(r.titular for r in self.rooms), len(self.rooms)), Task(CALLS, TITLES[CALLS], self.calls, len(last_school_days(self.days, today)) * len(self.rooms))]
        asked = [(p, r) for p in due_periods(self.periods, today) for r in self.rooms if r.structure == p.structure]
        if asked:
            names = " et ".join(dict.fromkeys(p.label for p, _r in asked))
            found.append(Task(PROCLAIMED, f"{TITLES[PROCLAIMED]} : {names}", sum(p.answered_by(r.proclaimed) for p, r in asked), len(asked)))
        return sorted((t for t in found if t.total and SUBJECT_OF[t.code] in sees), key=lambda t: (t.share, t.label))

    def danger(self, sees: frozenset[str], today: date) -> "Danger | None":
        """Asks for both subjects: one sign alone is not what is counted here."""
        if self.state != READ or self.days is None or not {ATTENDANCE, RESULTS} <= sees or not self.facts:
            return None
        both = absent = failing = 0
        for f in self.facts:
            seen = look(history_of(f.called, list(f.excused), self.days, today), today)
            missing = bool(seen and _LONG_ABSENCES & {s.code for s in seen.signs})
            both, absent, failing = both + (missing and f.failed is True), absent + (missing and f.failed is not True), failing + (not missing and f.failed is True)
        return Danger(self.pupils, both, absent, failing)


def due_periods(periods: Iterable[Period], today: date) -> list[Period]:
    """In each calendar, the last period whose lists should be out by now."""
    last: dict[str, Period] = {}
    for p in sorted(periods, key=lambda p: p.ends_on):
        if p.ends_on + timedelta(days=DAYS_TO_PROCLAIM) <= today:
            last[p.structure] = p
    return list(last.values())


@dataclass(frozen=True, slots=True)
class Danger:
    pupils: int
    both: int                             # long absences AND a failed list
    absent: int                           # long absences only
    failing: int                          # a failed list only

    def __add__(self, other: "Danger") -> "Danger":
        return Danger(self.pupils + other.pupils, self.both + other.both, self.absent + other.absent, self.failing + other.failing)

    @property
    def share(self) -> float:
        return round(self.both * 100 / self.pupils, 1) if self.pupils else 0.0


@dataclass(frozen=True, slots=True)
class WorkLine:
    school: SchoolWork
    tasks: tuple[Task, ...]
    danger: Danger | None

    @property
    def to_finish(self) -> int:
        return sum(1 for t in self.tasks if t.left)


def lines(schools: Iterable[tuple[SchoolWork, frozenset[str]]], today: date) -> list[WorkLine]:
    """The school with the most left to finish first."""
    found = [WorkLine(s, tuple(s.tasks(sees, today)), s.danger(sees, today)) for s, sees in schools if s.state == READ]
    return sorted(found, key=lambda x: (-x.to_finish, sum(t.share for t in x.tasks) / len(x.tasks) if x.tasks else 100, x.school.name))


def all_danger(found: Iterable[WorkLine]) -> Danger | None:
    held = [x.danger for x in found if x.danger]
    return sum(held[1:], held[0]) if held else None


WHY_NO_WORK = WHY_MISSING
__all__ = ["NO_PUPILS", "NO_YEAR", "Danger", "Period", "PupilFacts", "Room", "SchoolWork", "Task", "WorkLine", "all_danger", "due_periods", "lines"]
