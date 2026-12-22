"""V2 lot 4c — « Le bulletin de cette année est arrivé » (owner 2026-11-26): pure rules of the parent project.
tools/ci/pedagogy_model_change_postgres_integration.py proves the whole flow over real HTTP + PostgreSQL."""
from pathlib import Path

import pytest

from edusync.modules.pedagogy.domain import model_change as mc

ROOT = Path(__file__).resolve().parents[2]


def line(code, order, p, exam=True, calculable=True, taught=True):
    return {"course_code": code, "sort_order": order, "has_exam": exam, "calculable": calculable, "taught": taught,
            "max_p1": p, "max_p2": p, "max_ex1": 2 * p if exam else 0, "max_p3": p, "max_p4": p, "max_ex2": 2 * p if exam else 0,
            "max_p5": 0, "max_p6": 0, "max_ex3": 0}


def test_the_parents_locked_formula_half_up_within_the_new_maximum():
    assert mc.convert(7, 10, 20) == 14 and mc.convert(15, 20, 10) == 8 and mc.convert(5, 20, 10) == 3     # 7.5 → 8, 2.5 → 3
    assert mc.convert(0, 10, 20) == 0 and mc.convert(10, 10, 20) == 20 and mc.convert(13, 40, 30) == 10  # 9.75 → 10
    for bad in ((-1, 10, 20), (11, 10, 20), (5, 0, 20), (5, 10, 0)):
        with pytest.raises(mc.ModelChangeError):
            mc.convert(*bad)


def test_the_five_kinds_of_differences_and_the_course_not_taught_here():
    old = [line("RELIGION", 1, 10), line("DROIT", 2, 10), line("ANGLAIS", 3, 30), line("DOC", 4, 30), line("HISTOIRE", 5, 10)]
    new = [line("RELIGION", 1, 10), line("DOC", 2, 30), line("ANGLAIS", 3, 30), line("DROIT", 4, 20),
           line("ENTREPRENEURIAT", 5, 20, calculable=False, taught=False)]
    kinds = {(d["type"], d["course_code"]) for d in mc.differences(old, new)}
    assert ("PONDERATION_MODIFIEE", "DROIT") in kinds and ("COURS_AJOUTE", "ENTREPRENEURIAT") in kinds
    assert ("NON_ENSEIGNE", "ENTREPRENEURIAT") in kinds and ("COURS_RETIRE", "HISTOIRE") in kinds
    assert {c for k, c in kinds if k == "ORDRE_MODIFIE"} == {"DOC", "DROIT"}                 # ANGLAIS keeps its place
    assert mc.differences(old, old) == []
    assert {d["type"] for d in mc.differences([line("X", 1, 10)], [line("X", 1, 10, calculable=False)])} == {"COURS_DEVENU_NON_CALCULABLE"}
    assert set(mc.LABELS) >= {d["type"] for d in mc.differences(old, new)}


def test_marks_whose_maximum_changed_are_converted_the_others_untouched_and_nothing_lost():
    new = [line("DROIT", 1, 20), line("FRANCAIS", 2, 40)]
    grades = [{"id": "g1", "course_code": "DROIT", "period_code": "P1", "status": "NOTE", "value": 7, "max_value": 10},
              {"id": "g2", "course_code": "DROIT", "period_code": "EX1", "status": "NOTE", "value": 15, "max_value": 20},
              {"id": "g3", "course_code": "FRANCAIS", "period_code": "P1", "status": "NOTE", "value": 31, "max_value": 40},
              {"id": "g4", "course_code": "DROIT", "period_code": "P2", "status": "ABSENT", "value": None, "max_value": 10},
              {"id": "g5", "course_code": "HISTOIRE", "period_code": "P1", "status": "NOTE", "value": 6, "max_value": 10}]
    conversions, kept = mc.plan_conversions(grades, new)
    assert {(c.grade_id, c.new_value, c.new_max) for c in conversions} == {("g1", 14, 20), ("g2", 30, 40)}
    assert [k["grade_id"] for k in kept] == ["g5"]                               # a removed course: the mark is kept, not converted


def test_same_bulletin_same_signature_whatever_the_school_teaches():
    a = [line("RELIGION", 1, 10), line("ENTREPRENEURIAT", 2, 20, taught=True)]
    b = [line("RELIGION", 1, 10), line("ENTREPRENEURIAT", 2, 20, taught=False)]
    assert mc.signature(a) == mc.signature(b) and len(mc.signature(a)) == 64
    assert mc.signature(a) != mc.signature([line("RELIGION", 1, 10), line("ENTREPRENEURIAT", 2, 30)])


def test_flow_is_guarded_traced_and_shared_without_naming_the_school():
    api = (ROOT / "backend/src/edusync/modules/pedagogy/api/model_changes.py").read_text(encoding="utf-8")
    assert api.count("Depends(require_school_actor)") >= 9 and api.count("Depends(require_pedagogy)") >= 9 and 'text(f"' not in api
    desk = (ROOT / "backend/src/edusync/adapters/postgres_model_changes.py").read_text(encoding="utf-8")   # SQL in the adapter (1.25.18)
    # who may change it: the direction (section) or a titular of the level (owner 2026-12-22, domain.model_change.may_change)
    assert "mc.may_change(" in api and "'CONVERSION'" in desk and "pedagogy_grade_conversions" in desk and 'text(f"' not in desk
    mig = (ROOT / "backend/migrations/0130_pedagogy_model_changes.sql").read_text(encoding="utf-8")
    assert "SECURITY DEFINER" in mig and "count(DISTINCT r.school_id)" in mig and "r.school_id <> p_school" in mig
    assert "RETURNS TABLE(signature text, lines jsonb, schools bigint, first_reported timestamptz)" in mig   # never a school id
    for f in ("adapters/postgres_teaching.py", "adapters/postgres_grades.py", "adapters/postgres_pedagogy_followup.py"):
        assert "l.taught" in (ROOT / "backend/src/edusync" / f).read_text(encoding="utf-8"), f
