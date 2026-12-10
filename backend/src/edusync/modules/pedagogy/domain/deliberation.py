"""The first deliberation of the year (V2, owner 2026-11-27, préfet des études: « la délibération se fait ensemble, les
critères sont fixés par l'école »). Pure rules: marks in, proposals out — the conseil de classe sees them and validates.

Criteria of the school (for the whole school, a degree or one class):
* `deliberate_from`: the percentage from which a pupil under the success threshold is raised (e.g. 47);
* `success`: the school's success threshold (the law: 50; some schools ask 53, 55);
* `light_margin`: a course failed by at most this many points of percentage under the half is a LIGHT failure (e.g. 10:
  a course on 80 with 35 or more); the others are DEEP failures;
* `max_light`: how many light failures the péréquation may erase for one pupil (None: no limit).

Rules (owner):
1. relèvement — a pupil from `deliberate_from` up to the success threshold is brought to it: points are ADDED where he
   fails, the course closest to the half first, in the cell with the most room (any column); the raised pupils never
   pass those who had already succeeded, and keep their own order;
2. péréquation — points are MOVED (the total does not change) from a strong course, which stays above the half, to the
   light failures; deep failures are never erased;
3. what is left: no failure → succeeds (first session); failures left → repêchage in those courses (7e EB to 3e only);
   a mark missing → rattrapage in those courses; under `deliberate_from` → not deliberated.
Every move is returned (course, period, before, after) so the conseil de classe sees it and may change it by hand.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

from edusync.modules.pedagogy.domain import results as rs


@dataclass(frozen=True)
class Criteria:
    deliberate_from: float = 50.0
    success: float = 50.0
    light_margin: float = 10.0
    max_light: int | None = None
    repechage: bool = True                      # 7e EB to 3e des humanités; never in 4e, nor at the primary
    financial_courses: int = 0                  # owner 2026-11-28: a pupil who succeeded but owes fees → repêchage in N (≤ 3) main courses


@dataclass
class Move:
    course_code: str
    period: str
    before: int
    after: int
    reason: str                                 # RELEVEMENT | PEREQUATION


@dataclass
class Proposal:
    student_id: str
    name: str
    percent_before: float | None
    percent_after: float | None
    decision: str                               # REUSSITE | REPECHAGE | RATTRAPAGE | NON_DELIBERE | ECHEC
    repechage: list[str] = field(default_factory=list)
    rattrapage: list[str] = field(default_factory=list)
    moves: list[Move] = field(default_factory=list)
    marks: dict[str, dict[str, int]] = field(default_factory=dict)
    financial: bool = False                     # sent to the repêchage by the school's financial rule (his marks do not count)


def _year_cells(line: rs.Line, structure: str) -> list[str]:
    return [p for p in dict(rs.STRUCTURES[structure])["TG"] if line.applies(p)]


def _course(line: rs.Line, structure: str, marks: dict[str, dict[str, int]]) -> tuple[int, int]:
    cells = _year_cells(line, structure)
    return sum(marks.get(line.course_code, {}).get(p) or 0 for p in cells), sum(line.maxima[p] for p in cells)


def _half(maximum: int) -> int:
    return math.ceil(maximum / 2)


def failures(lines: list[rs.Line], structure: str, marks: dict[str, dict[str, int]], c: Criteria) -> tuple[list[rs.Line], list[rs.Line]]:
    """(light, deep) failed courses of the year, the closest to the half first."""
    light, deep = [], []
    for line in lines:
        if not line.calculable:
            continue
        got, mx = _course(line, structure, marks)
        if mx and got < _half(mx):
            (light if got * 100 >= (50 - c.light_margin) * mx else deep).append(line)
    key = lambda line: _course(line, structure, marks)[0] / max(1, _course(line, structure, marks)[1])
    return sorted(light, key=key, reverse=True), sorted(deep, key=key, reverse=True)


def _add(line: rs.Line, structure: str, marks: dict, points: int, reason: str, moves: list[Move]) -> int:
    """Add up to `points` to the course, the cell with the most room first; returns what was added."""
    added = 0
    while added < points:
        cells = [(line.maxima[p] - (marks[line.course_code].get(p) or 0), p) for p in _year_cells(line, structure)]
        room, p = max(cells)
        if room <= 0:
            break
        step = min(room, points - added)
        before = marks[line.course_code].get(p) or 0
        marks[line.course_code][p] = before + step
        moves.append(Move(line.course_code, p, before, before + step, reason))
        added += step
    return added


def _take(line: rs.Line, structure: str, marks: dict, points: int, moves: list[Move]) -> int:
    """Take up to `points` from a strong course, the fullest cell first, never under the half of the course."""
    got, mx = _course(line, structure, marks)
    points = min(points, got - _half(mx))
    taken = 0
    while taken < points:
        p = max(_year_cells(line, structure), key=lambda q: marks[line.course_code].get(q) or 0)
        value = marks[line.course_code].get(p) or 0
        if value <= 0:
            break
        step = min(value, points - taken)
        marks[line.course_code][p] = value - step
        moves.append(Move(line.course_code, p, value, value - step, "PEREQUATION"))
        taken += step
    return taken


def main_courses(lines: list[rs.Line], structure: str, n: int) -> list[str]:
    """The N main courses of the class: the biggest maxima of the year (the programme's order between equals)."""
    ranked = sorted((line for line in lines if line.calculable), key=lambda line: -_course(line, structure, {})[1])
    return [line.label for line in ranked[:max(0, min(3, n))]]


def deliberate(lines: list[rs.Line], structure: str, pupils: list[dict], marks: dict[str, dict[str, dict[str, int]]], c: Criteria,
               debtors: frozenset[str] | set[str] = frozenset()) -> list[Proposal]:
    """The proposals of the first deliberation for a class (abandons left out). `debtors`: pupils with fees overdue."""
    financial = main_courses(lines, structure, c.financial_courses) if c.repechage and c.financial_courses else []
    results = {r.student_id: r for r in rs.class_results(lines, structure, "TG", pupils, marks)}
    maximum = sum(_course(line, structure, {})[1] for line in lines if line.calculable)
    success_total = math.ceil(c.success * maximum / 100)
    succeeded = [r for r in results.values() if r.status == "CLASSE" and r.total is not None and r.total >= success_total]
    ceiling = min((r.total for r in succeeded), default=maximum)           # never pass those who had already succeeded
    raised = sorted((r for r in results.values() if r.status == "CLASSE" and r.percent is not None
                     and c.deliberate_from <= float(r.percent) < c.success), key=lambda r: -(r.total or 0))
    goal = {r.student_id: min(ceiling, success_total + (len(raised) - 1 - i)) for i, r in enumerate(raised)}   # own order kept
    out = []
    for p in pupils:
        if p.get("left"):
            continue
        r = results[p["student_id"]]
        own = {k: dict(v) for k, v in marks.get(p["student_id"], {}).items()}
        for line in lines:
            own.setdefault(line.course_code, {})
        prop = Proposal(p["student_id"], p["name"], float(r.percent) if r.percent is not None else None, None, "NON_DELIBERE", marks=own)
        if r.status == "NON_CLASSE":
            prop.decision, prop.rattrapage = "RATTRAPAGE", list(r.missing)
            out.append(prop)
            continue
        total = r.total or 0
        if p["student_id"] in goal:                                         # 1. relèvement
            need = max(0, goal[p["student_id"]] - total)
            light, deep = failures(lines, structure, own, c)
            for line in light + deep + sorted((x for x in lines if x.calculable), key=lambda x: _course(x, structure, own)[0] / max(1, _course(x, structure, own)[1])):
                if need <= 0:
                    break
                got, mx = _course(line, structure, own)
                aim = max(0, _half(mx) - got) if line in light + deep else need
                need -= _add(line, structure, own, min(need, aim or need), "RELEVEMENT", prop.moves)
            total = goal[p["student_id"]] - need
        elif float(r.percent or 0) < c.deliberate_from:
            prop.percent_after = prop.percent_before
            out.append(prop)                                                # not deliberated
            continue
        light, deep = failures(lines, structure, own, c)                    # 2. péréquation
        for line in light[: c.max_light if c.max_light is not None else len(light)]:
            got, mx = _course(line, structure, own)
            need = _half(mx) - got
            donors = sorted((d for d in lines if d.calculable and d not in light + deep),
                            key=lambda d: _course(d, structure, own)[0] - _half(_course(d, structure, own)[1]), reverse=True)
            room = sum(max(0, _course(d, structure, own)[0] - _half(_course(d, structure, own)[1]) - 1) for d in donors)
            if room < need:
                continue                                                    # not enough to give: the failure stays
            given = 0
            for d in donors:
                if given >= need:
                    break
                d_got, d_mx = _course(d, structure, own)
                given += _take(d, structure, own, min(need - given, d_got - _half(d_mx) - 1), prop.moves)
            _add(line, structure, own, given, "PEREQUATION", prop.moves)
        light, deep = failures(lines, structure, own, c)                    # 3. what is left
        left = [line.label for line in light + deep]
        prop.percent_after = float(rs.percent(total, maximum)) if maximum else None
        if not c.repechage:                                                 # primary: the percentage alone decides
            prop.decision = "REUSSITE" if total >= success_total else "ECHEC"
        elif left:
            prop.decision, prop.repechage = "REPECHAGE", left
        else:
            prop.decision = "REUSSITE" if total >= success_total else "ECHEC"
        if prop.decision == "REUSSITE" and financial and p["student_id"] in debtors:     # the school's financial rule
            prop.decision, prop.repechage, prop.financial = "REPECHAGE", list(financial), True
        out.append(prop)
    return out


# ---------------------------------------------------------------------------------------------------------------------
# Second deliberation (owner 2026-11-27/28): after the repêchage, given in % by the teachers of the courses.
# The law: under 50 % at a repêchage the pupil has failed (« reprend »), whatever his percentage of the year.
# A pupil sent by the school's financial rule succeeds once he has sat it: his repêchage marks do not count.
REPECHAGE_PASS = 50


@dataclass
class SecondDecision:
    student_id: str
    name: str
    courses: list[dict]                         # [{code, label, percent}]
    financial: bool
    decision: str                               # A_REUSSI | A_ECHOUE | EN_ATTENTE (a % is still missing)
    failed: list[str] = field(default_factory=list)


def second_round(first: list[dict], percents: dict[tuple[str, str], int | None], code_of: dict[str, str]) -> list[SecondDecision]:
    """The second deliberation, pupil by pupil, for the pupils the first one sent to the repêchage."""
    out = []
    for p in first:
        if p.get("decision") != "REPECHAGE":
            continue
        courses = [{"code": code_of.get(label, label), "label": label, "percent": percents.get((p["student_id"], code_of.get(label, label)))}
                   for label in p.get("repechage", [])]
        financial = bool(p.get("financial"))
        failed = [c["label"] for c in courses if c["percent"] is not None and c["percent"] < REPECHAGE_PASS]
        if financial:
            decision = "A_REUSSI"
        elif any(c["percent"] is None for c in courses):
            decision = "EN_ATTENTE"
        else:
            decision = "A_ECHOUE" if failed else "A_REUSSI"
        out.append(SecondDecision(p["student_id"], p.get("name", ""), courses, financial, decision, [] if financial else failed))
    return out


def bulletin_decision(first: dict | None, second: dict | None) -> tuple[str, list[str], dict[str, int]]:
    """What the bulletin says at the end of the year: (PASSE | DOUBLE | REPECHAGE | "", courses of the repêchage,
    course code → % written in the repêchage column). A rattrapage is not decided yet: nothing is written."""
    if not first:
        return "", [], {}
    d = first.get("decision")
    if d == "REUSSITE":
        return "PASSE", [], {}
    if d in ("ECHEC", "NON_DELIBERE"):
        return "DOUBLE", [], {}
    if d != "REPECHAGE":
        return "", [], {}
    courses = list(first.get("repechage", []))
    if not second:
        return "REPECHAGE", courses, {}
    shown = {} if second.get("financial") else {c["code"]: c["percent"] for c in second.get("courses", []) if c.get("percent") is not None}
    return {"A_REUSSI": "PASSE", "A_ECHOUE": "DOUBLE"}.get(second.get("decision"), "REPECHAGE"), courses, shown
