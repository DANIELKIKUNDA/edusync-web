"""What the assistant notices in the classes, and whom it tells (V2 lot 4g, owner 2026-11-26). Pure: it only tells.

* the titular — « Votre classe est prête : proclamez … »; the marks of a pupil who arrived late, that he may give;
* each teacher — the catch-up marks still missing in his courses for the periods already over;
* the direction of the section — the classes whose period is over for 3 days or more and still not proclaimed."""
from __future__ import annotations

from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any

from edusync.modules.pedagogy.domain import missing as ms
from edusync.modules.pedagogy.domain import results as rs
from edusync.modules.pedagogy.domain.followup import shortened

DIRECTION = "pedagogy.calendar.manage"
LATE_FOR_DIRECTION = 3                 # days after the end of a period before the direction is told « pas encore proclamée »
NEVER_TWICE_WITHIN = 2                 # days
_READY, _LATE, _CATCH_UP = "Votre classe est prête à être proclamée", "Élèves arrivés en retard : cotes à donner", "Cotes de rattrapage à donner"


@dataclass(frozen=True, slots=True)
class ClassView:
    """One class as the assistant sees it."""
    row: Mapping[str, Any]                        # id, label, section, titular_user
    structure: str
    states: Mapping[str, Mapping[str, Any]]       # the periods of its calendar
    sheet: Mapping[str, Any]
    arrivals: Mapping[str, date | None] = field(default_factory=dict)
    caught_up: frozenset[tuple[str, str, str]] = frozenset()

    @property
    def periods_done(self) -> list[str]:
        return periods_done(self.states)


def periods_done(states: Mapping[str, Mapping[str, Any]]) -> list[str]:
    return [p for p in rs.SIMPLE if states.get(p, {}).get("state") in ("OPEN", "CLOSED")]


@dataclass(slots=True)
class Notes:
    personal: dict[tuple[str, str], list[str]] = field(default_factory=dict)       # (title, user) → lines
    sections: dict[tuple[str, str], list[str]] = field(default_factory=dict)       # (code, label) → classes not proclaimed

    def to(self, title: str, user_id, line: str) -> None:
        if user_id:
            self.personal.setdefault((title, str(user_id)), []).append(line)

    def messages(self) -> list[tuple[str, str, str]]:
        """(user, title, body): the classes ready first, then the late pupils, then the catch-up marks."""
        order = {_READY: 0, _LATE: 1, _CATCH_UP: 2}
        return [(user, title, shortened(lines)) for (title, user), lines in sorted(self.personal.items(), key=lambda kv: order[kv[0][0]])]


def _name(column: str) -> str:
    return "l’année" if column == "TG" else rs.LABELS[column]


def notice(classes: list[ClassView], *, teachers: Mapping[tuple[str, str], str], proclaimed: set[tuple[str, str]], today: date) -> Notes:
    notes = Notes()
    for c in classes:
        _proclamation(c, proclaimed, today, notes)
        if c.periods_done:
            _missing_marks(c, teachers, notes)
    return notes


def _proclamation(c: ClassView, proclaimed: set[tuple[str, str]], today: date, notes: Notes) -> None:
    """The first column over and not proclaimed: ready → the titular; late → the direction of the section."""
    done, class_id = c.periods_done, str(c.row["id"])
    waiting = next(((code, src) for code, src in rs.STRUCTURES[c.structure] if all(p in done for p in src) and (class_id, code) not in proclaimed), None)
    if waiting is None:
        return
    code, src = waiting
    count = Counter(r.status for r in rs.class_results(c.sheet["lines"], c.structure, code, c.sheet["pupils"], c.sheet["marks"]))
    ranked, unranked = count["CLASSE"], count["NON_CLASSE"]
    if ranked and not unranked:
        notes.to(_READY, c.row["titular_user"], f"{c.row['label']} : proclamez les résultats de {_name(code)}.")
    if ranked + unranked and max(c.states[p]["ends_on"] for p in src) + timedelta(days=LATE_FOR_DIRECTION) <= today:
        notes.sections.setdefault((c.row["section_code"], c.row["section_label"]), []).append(
            f"{c.row['label']} — {_name(code)}" + (f" ({unranked} non classé{'s' if unranked > 1 else ''})" if unranked else ""))


def _missing_marks(c: ClassView, teachers: Mapping[tuple[str, str], str], notes: Notes) -> None:
    """The marks still missing for the periods over: to the course teacher; a late pupil's: to the titular."""
    ends = {p: s["ends_on"] for p, s in c.states.items() if s.get("ends_on")}
    per_course: dict[tuple[str, str], int] = {}
    for e in ms.analyse(c.sheet["lines"], c.structure, c.sheet["pupils"], c.sheet["marks"], c.sheet["absent"], c.periods_done, dict(c.arrivals), ends, set(c.caught_up)):
        gaps = [(course["course_code"], g) for course in e["courses"] for g in course["gaps"]]
        late = sum(1 for _, g in gaps if g["reason"] == "ARRIVE_APRES")
        if late:
            notes.to(_LATE, c.row["titular_user"], f"{e['name']} ({c.row['label']}) : {late} cote{'s' if late > 1 else ''} de rattrapage, vous pouvez les donner.")
        for course, g in gaps:
            if g["reason"] != "ARRIVE_APRES":
                per_course[course, g["period"]] = per_course.get((course, g["period"]), 0) + 1
    labels = {line.course_code: line.label for line in c.sheet["lines"]}
    order = list(dict.fromkeys(course for course, _ in per_course))
    for (course, period), n in sorted(per_course.items(), key=lambda kv: order.index(kv[0][0])):
        notes.to(_CATCH_UP, teachers.get((str(c.row["id"]), course)), f"{labels[course]} — {c.row['label']} ({rs.LABELS[period]}) : {n} élève{'s' if n > 1 else ''} sans cote")
