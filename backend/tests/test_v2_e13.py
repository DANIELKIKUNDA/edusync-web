"""E13 — the « points scolaires » of the 4e: the year's marks redone to the percentage the school decided (owner 2026-11-27)."""
import random

import pytest

from edusync.modules.pedagogy.domain import e13
from edusync.modules.pedagogy.domain import results as rs
from edusync.modules.pedagogy.domain.referential import load

REF = load()


def _lines(cls):
    P = sorted(next(p for p in REF.programmes if p["class"] == cls)["lines"], key=lambda l: l["order"])
    return [rs.Line(l["course"], l["course"], dict(zip(rs.SIMPLE, l["max"])), calculable=l["calculable"], has_exam=l["exam"]) for l in P]


def test_the_bulletin_percentage_rounds_back_to_the_e13_integer():
    for maximum in (1480, 2600, 3120, 4800):
        for pct in range(40, 100):
            total = e13.target_total(pct, maximum)
            assert int(rs.percent(total, maximum).to_integral_value(rounding="ROUND_HALF_UP")) == pct


@pytest.mark.parametrize("cls", ["4CG", "4SOC", "4MG"])
def test_the_year_gives_exactly_the_decided_percentage_and_keeps_the_profile(cls):
    if not any(p["class"] == cls for p in REF.programmes):
        pytest.skip(f"{cls} absent du référentiel")
    lines = _lines(cls)
    random.seed(7)
    strong = lines[0].course_code
    marks = {l.course_code: {p: (int(m * .9) if l.course_code == strong else random.randint(int(m * .3), int(m * .6)))
                             for p, m in l.maxima.items() if m and l.applies(p)} for l in lines}
    for pct in (52, 64, 69, 81):
        new = e13.rescale(lines, "SEMESTRIEL", marks, pct)
        r = rs.class_results(lines, "SEMESTRIEL", "TG", [{"student_id": "x", "name": "X"}], {"x": new})[0]
        assert r.status == "CLASSE" and int(r.percent.to_integral_value(rounding="ROUND_HALF_UP")) == pct, (cls, pct, r.percent)
        assert all(0 <= v <= lines[[l.course_code for l in lines].index(c)].maxima[p] for c, ps in new.items() for p, v in ps.items())
        ratio = lambda c: sum(new[c].values()) / sum(m for p, m in lines[[l.course_code for l in lines].index(c)].maxima.items() if p in new[c])
        others = [ratio(l.course_code) for l in lines if l.calculable and l.course_code != strong and l.course_code in new]
        assert ratio(strong) >= max(others) - 1e-9                   # still strongest where he was strong


def test_missing_marks_are_filled_and_a_weak_course_may_stay_under_half():
    lines = _lines("4CG")
    marks = {l.course_code: {p: m // 2 for p, m in l.maxima.items() if m and l.applies(p)} for l in lines}
    weak = lines[1].course_code
    marks[weak] = {p: m // 10 for p, m in lines[1].maxima.items() if m and lines[1].applies(p)}
    marks.pop(lines[2].course_code)                                     # a course without any mark
    new = e13.rescale(lines, "SEMESTRIEL", marks, 58)
    assert lines[2].course_code in new and all(v is not None for v in new[lines[2].course_code].values())
    assert sum(new[weak].values()) * 2 < sum(m for p, m in lines[1].maxima.items() if p in new[weak])   # not forced to pass
    with pytest.raises(e13.E13Error):
        e13.target_total(101, 2000)
