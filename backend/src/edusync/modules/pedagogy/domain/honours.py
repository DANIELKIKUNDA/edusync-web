"""The palmarès and the best pupils (owner, 2026-12-27: « les palmarès sont toujours faits pour chaque section … les 3 sections
sont comme des écoles indépendantes »). Pure rules.

A palmarès is made of the lists already PROCLAIMED, never of marks that still move: a class not proclaimed is named, and its
pupils are not in the totals. At the end of the year the decision of the conseil de classe comes before the percentage: a pupil
sent to the repêchage has not succeeded in the first session. Pupils of different classes are compared in percentage, since the
maxima differ; the same percentage gives the same place. The maternelle gives no marks: its palmarès names the children who
finished the year, without place nor percentage."""
from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

from edusync.modules.pedagogy.domain import results as rs
from edusync.modules.pedagogy.domain.deliberation import bulletin_decision
from edusync.modules.pedagogy.domain.proclamation import observation

PASSED, PASSED_AFTER, WAITING, FAILED, UNRANKED, LEFT, FINISHED, DECEASED = "PASSED", "PASSED_AFTER", "WAITING", "FAILED", "UNRANKED", "LEFT", "FINISHED", "DECEASED"
ORDER = (PASSED, PASSED_AFTER, WAITING, FAILED, UNRANKED, LEFT, DECEASED, FINISHED)
YEAR = "TG"
HEADINGS = {PASSED: "Ont réussi", PASSED_AFTER: "Ont réussi après le repêchage", WAITING: "Au repêchage, pas encore décidé", FAILED: "N’ont pas réussi",
            UNRANKED: "Non classés", LEFT: "Ont abandonné", DECEASED: "Décès", FINISHED: "Ont terminé l’année"}
NOT_PROCLAIMED, NO_PROGRAMME, EMPTY, NOT_OVER, READY = "NOT_PROCLAIMED", "NO_PROGRAMME", "EMPTY", "NOT_OVER", "READY"
WHY = {NOT_PROCLAIMED: "Résultats pas encore proclamés", NO_PROGRAMME: "Programme pas encore en service", EMPTY: "Aucun élève inscrit",
       NOT_OVER: "L’année scolaire n’est pas encore finie"}
BEST_OF_CLASS, BEST_OF_GROUP = 3, 10
CLOSING = timedelta(days=31)             # the palmarès of the maternelle is prepared during the last month


def without_marks(section_code: str) -> bool:
    return section_code.strip().upper().startswith("MAT")


def year_ends(end: date, today: date) -> bool:
    return today >= end - CLOSING


def group_of(option: str | None, cycle: str | None) -> str:
    """What the best pupils of the secondary are gathered under: the option, or the éducation de base, which has none."""
    return option or ("Éducation de base" if cycle == "EB" else "Sans option")


@dataclass(frozen=True, slots=True)
class Pupil:
    student_id: str
    name: str
    sex: str | None
    outcome: str
    place: int | None = None
    total: int | None = None
    maximum: int = 0
    percent: Decimal | None = None
    note: str = ""                       # the courses of the repêchage, the marks missing

    @property
    def mention(self) -> str:
        """A pupil the conseil de classe let pass under 50 % has no mention: the scale would call it a failure."""
        return observation(self.percent) if self.outcome in (PASSED, PASSED_AFTER) and (self.percent or 0) >= rs.SUCCESS_PERCENT else ""


@dataclass(frozen=True, slots=True)
class ClassRoll:
    id: str
    label: str
    group: str
    titular: str
    state: str
    pupils: tuple[Pupil, ...] = ()
    proclaimed_on: str | None = None
    decided: bool = False                # the conseil de classe has decided (end of the year)
    level: str = ""                      # « 5e primaire »: what the classes of several schools are compared on

    def of(self, outcome: str) -> list[Pupil]:
        return [p for p in self.pupils if p.outcome == outcome]

    @property
    def counts(self) -> dict[str, dict[str, Any]]:
        return tally([self])

    def best(self, limit: int = BEST_OF_CLASS) -> list["Laureate"]:
        return best([self], limit)


@dataclass(frozen=True, slots=True)
class Laureate:
    place: int
    class_label: str
    pupil: Pupil


def _outcome(result: rs.PupilResult, column: str, first: Mapping[str, Any] | None, second: Mapping[str, Any] | None) -> tuple[str, str]:
    if result.status == "NON_CLASSE":
        return UNRANKED, result.motive
    if column == YEAR and first:
        said, courses, _marks = bulletin_decision(dict(first), dict(second) if second else None)
        found = {"PASSE": PASSED_AFTER if first.get("decision") == "REPECHAGE" else PASSED, "DOUBLE": FAILED, "REPECHAGE": WAITING}.get(said)
        if found:
            return found, f"Repêchage : {', '.join(courses)}" if courses else ""
    return PASSED if result.success else FAILED, ""


_GONE = {"ABANDON": LEFT, "DECEASED": DECEASED}


def marked_class(id: str, label: str, group: str, titular: str, column: str, results: Iterable[rs.PupilResult], roll: Iterable[Mapping[str, Any]],
                 first: Iterable[Mapping[str, Any]] = (), second: Iterable[Mapping[str, Any]] = (), proclaimed_on: str | None = None) -> ClassRoll:
    """`results`: the list as it was read; `roll`: the pupils of the class, for those who left (the list does not name them)."""
    one, two = {p["student_id"]: p for p in first}, {p["student_id"]: p for p in second}
    read = []
    for r in results:
        outcome, note = _outcome(r, column, one.get(r.student_id), two.get(r.student_id))
        read.append(Pupil(r.student_id, r.name, r.sex, outcome, r.place, r.total, r.maximum, r.percent, note))
    named = {p.student_id for p in read}
    read += [Pupil(p["student_id"], p["name"], p["sex"], _GONE[p["left"]]) for p in roll if p["left"] in _GONE and p["student_id"] not in named]
    return ClassRoll(id, label, group, titular, READY, _sorted(read), proclaimed_on, column == YEAR and bool(one))


def unmarked_class(id: str, label: str, titular: str, roll: Iterable[Mapping[str, Any]], over: bool) -> ClassRoll:
    pupils = [Pupil(p["student_id"], p["name"], p["sex"], _GONE.get(p["left"], FINISHED)) for p in roll if p["left"] != "TRANSFERRED"]
    return ClassRoll(id, label, "", titular, EMPTY if not pupils else READY if over else NOT_OVER, _sorted(pupils))


def _sorted(pupils: Iterable[Pupil]) -> tuple[Pupil, ...]:
    return tuple(sorted(pupils, key=lambda p: (ORDER.index(p.outcome), p.place or 10_000, p.name)))


_ROWS: dict[str, Callable[[Pupil], bool]] = {
    "enrolled": lambda p: True, "left": lambda p: p.outcome == LEFT, "deceased": lambda p: p.outcome == DECEASED, "taking_part": lambda p: p.outcome not in _GONE.values(), "passed": lambda p: p.outcome == PASSED,
    "passed_after": lambda p: p.outcome == PASSED_AFTER, "waiting": lambda p: p.outcome == WAITING, "failed": lambda p: p.outcome == FAILED, "unranked": lambda p: p.outcome == UNRANKED}


def tally(classes: Iterable[ClassRoll]) -> dict[str, dict[str, Any]]:
    """Girls, boys, total; the percentage of those who left is over the enrolled, the others over those who took part."""
    pupils = [p for c in classes for p in c.pupils]
    table: dict[str, dict[str, Any]] = {}
    for key, keep in _ROWS.items():
        kept = [p for p in pupils if keep(p)]
        table[key] = {"girls": sum(p.sex == "F" for p in kept), "boys": sum(p.sex == "M" for p in kept), "total": len(kept)}
    for key, row in table.items():
        row["percent"] = None if key == "enrolled" else rs.percent(row["total"], table["enrolled" if key in ("left", "deceased", "taking_part") else "taking_part"]["total"])
    return table


def best(classes: Iterable[ClassRoll], limit: int) -> list[Laureate]:
    """Those who succeeded at once. The last place is never cut in two: equals enter together."""
    found = sorted(((c, p) for c in classes for p in c.of(PASSED) if p.percent is not None), key=lambda x: (-x[1].percent, x[1].name))
    out: list[Laureate] = []
    for i, (c, p) in enumerate(found):
        place = out[-1].place if out and out[-1].pupil.percent == p.percent else i + 1
        if place > limit:
            break
        out.append(Laureate(place, c.label, p))
    return out


@dataclass(frozen=True, slots=True)
class Section:
    code: str
    label: str
    column: str
    structure: str
    classes: tuple[ClassRoll, ...]

    @property
    def marked(self) -> bool:
        return not without_marks(self.code)

    @property
    def ready(self) -> tuple[ClassRoll, ...]:
        return tuple(c for c in self.classes if c.state == READY)

    @property
    def missing(self) -> tuple[ClassRoll, ...]:
        return tuple(c for c in self.classes if c.state != READY)

    @property
    def counts(self) -> dict[str, dict[str, Any]]:
        return tally(self.ready)

    def best(self) -> list[Laureate]:
        return best(self.ready, BEST_OF_GROUP) if self.marked else []

    def best_by_group(self) -> list[tuple[str, list[Laureate]]]:
        """Nothing to separate when the section has only one group (the primary has no option)."""
        groups: dict[str, list[ClassRoll]] = {}
        for c in self.ready:
            groups.setdefault(c.group, []).append(c)
        return [(g, found) for g, held in groups.items() if (found := best(held, BEST_OF_GROUP))] if len(groups) > 1 and self.marked else []
