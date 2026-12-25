"""« Qui voit quoi dans mon école » (owner, 2026-12-12) — the « in order » view is cut to the level the school opened."""
from edusync.modules.visibility.domain import policy as vp

FOLLOWUP = {"fee_label": "Frais mensuels", "period_label": "Octobre", "title": "Frais mensuels — jusqu’à Octobre", "column": "MONTH:2:Octobre",
            "currency": "CDF", "remaining": "45000", "expected": "90000", "rate": 50.0,
            "counts": {"students": 3, "in_order": 1, "not_in_order": 2, "partial": 1},
            "rows": [{"student_id": "a", "student_name": "AMANI", "status": "OK", "missing": [], "remaining": "0"},
                     {"student_id": "b", "student_name": "BORA", "status": "PARTIAL", "missing": ["Octobre (partiel)"], "remaining": "15000"},
                     {"student_id": "c", "student_name": "CIKU", "status": "NONE", "missing": ["Septembre", "Octobre"], "remaining": "30000"},
                     {"student_id": "d", "student_name": "DADA", "status": "NA", "missing": [], "remaining": "0"}]}


def test_level_1_shows_only_who_is_in_order():
    v = vp.standing_view(FOLLOWUP, 1)
    assert [set(r) for r in v["rows"]] == [{"student_id", "student_name", "in_order"}] * 3
    assert "remaining" not in v and v["counts"] == {"students": 3, "in_order": 1, "not_in_order": 2}
    assert [r["student_name"] for r in v["rows"]] == ["BORA", "CIKU", "AMANI"]           # not in order first, the « NA » pupil out


def test_level_2_adds_the_months_late_never_an_amount():
    v = vp.standing_view(FOLLOWUP, 2)
    ciku = next(r for r in v["rows"] if r["student_name"] == "CIKU")
    assert ciku["late"] == 2 and "remaining" not in ciku and "remaining" not in v


def test_level_3_adds_the_amounts():
    v = vp.standing_view(FOLLOWUP, 3)
    assert next(r for r in v["rows"] if r["student_name"] == "CIKU")["remaining"] == "30000" and v["remaining"] == "45000"


def test_money_capabilities_and_templates():
    assert vp.is_money("finance.dashboard.read") and vp.is_money("students.account.read") and not vp.is_money("students.read")
    assert all(0 <= lv <= vp.MAX_LEVEL[a] for t in vp.TEMPLATES.values() for a, lv in t.items())
    assert vp.UNCHOSEN["DIRECTION_SECTION"] == 4                                          # schools in service: nothing changes


def test_title_never_repeats_the_fee():
    assert vp.standing_view(FOLLOWUP, 1)["title"] == "Frais mensuels · Octobre"
    same = {**FOLLOWUP, "fee_label": "Minerval — Septembre", "period_label": "Minerval — Septembre"}
    assert vp.standing_view(same, 1)["title"] == "Minerval — Septembre"
