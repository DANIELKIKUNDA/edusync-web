"""V2 lot 4 — results of a class, parent project rules (owner 2026-11-22: « lis attentivement le programme père … le non
classés »). tools/ci/pedagogy_results_postgres_integration.py proves the same over real HTTP + PostgreSQL."""
from decimal import Decimal

import pytest

from edusync.modules.pedagogy.domain import grades as gd
from edusync.modules.pedagogy.domain import results as rs

MX = {"P1": 10, "P2": 10, "EX1": 20, "P3": 10, "P4": 10, "EX2": 20, "P5": 0, "P6": 0, "EX3": 0}
FR = rs.Line("FR", "Français", MX)
MA = rs.Line("MA", "Mathématiques", {k: v * 2 for k, v in MX.items()})
AC = rs.Line("AC", "Activités complémentaires", {**MX, "EX1": 0, "EX2": 0}, has_exam=False)
REL = rs.Line("REL", "Religion", MX, calculable=False)
LINES = [FR, MA, AC, REL]


def marks(fr, ma, ac, rel=None, col="P1"):
    return {"FR": {col: fr}, "MA": {col: ma}, "AC": {col: ac}, "REL": {col: rel}}


def test_totals_are_computed_and_only_calculable_courses_count():
    v, mx = rs.course_cell(FR, "SEMESTRIEL", "TOT_S1", {"P1": 7, "P2": 8, "EX1": 15})
    assert (v, mx) == (30, 40)
    assert rs.course_cell(FR, "SEMESTRIEL", "TOT_S1", {"P1": 7, "EX1": 15}) == (None, 40)          # one mark missing
    assert rs.course_cell(AC, "SEMESTRIEL", "TOT_S1", {"P1": 7, "P2": 8}) == (15, 20)            # no exam: never counted
    assert rs.course_cell(FR, "SEMESTRIEL", "TG", {c: MX[c] for c in rs.SIMPLE if MX[c]}) == (80, 80)
    total, mx, missing = rs.pupil_column(LINES, "SEMESTRIEL", "P1", marks(5, 10, 6))
    assert (total, mx, missing) == (21, 40, [])                                                    # religion is not calculable
    with pytest.raises(rs.ResultsError):
        rs.sources("SEMESTRIEL", "P5")
    assert rs.sources("TRIMESTRIEL", "TOT_T3") == ("P5", "P6", "EX3") and len(rs.sources("TRIMESTRIEL", "TG")) == 9


def test_a_missing_mark_makes_the_pupil_non_classe_abandon_apart_transfer_gone():
    pupils = [{"student_id": "1", "name": "AMANI", "sex": "F"}, {"student_id": "2", "name": "BAHATI", "sex": "M"},
              {"student_id": "3", "name": "CIZA", "sex": "M"}, {"student_id": "4", "name": "DUNIA", "sex": "F", "left": "ABANDON"},
              {"student_id": "5", "name": "ESPOIR", "sex": "M", "left": "TRANSFERRED"}, {"student_id": "6", "name": "FURAHA", "sex": None}]
    m = {"1": marks(8, 16, 9), "2": marks(5, None, 6), "3": marks(9, 16, 9), "4": marks(9, 20, 10), "6": marks(2, 4, 3)}
    res = rs.class_results(LINES, "SEMESTRIEL", "P1", pupils, m)
    assert [(r.name, r.status, r.place) for r in res] == [("CIZA", "CLASSE", 1), ("AMANI", "CLASSE", 2), ("FURAHA", "CLASSE", 3),
                                                          ("BAHATI", "NON_CLASSE", None), ("DUNIA", "ABANDON", None)]
    bahati = res[3]
    assert bahati.missing == ["Mathématiques"] and bahati.motive == "Cote manquante : Mathématiques" and bahati.total is None
    assert res[0].percent == Decimal("85.0") and rs.show_percent(res[1].percent) == "82,5"
    assert res[2].success is False and res[1].success is True                                  # under 50 % → échec
    stats = rs.statistics(res)
    assert stats["inscrits"] == {"F": 2, "G": 2, "T": 5, "percent": None}                      # transferred: not in the class
    assert stats["abandons"]["T"] == 1 and stats["abandons"]["percent"] == Decimal("20.0")
    assert stats["participants"]["T"] == 4 and stats["non_classes"]["T"] == 1
    assert stats["reussite"]["T"] == 2 and stats["echec"]["T"] == 1 and stats["reussite"]["percent"] == Decimal("50.0")
    assert stats["sexe_manquant"] == ["FURAHA"]


def test_an_absent_or_old_dispensed_mark_is_a_missing_mark():
    """« a » stays a reminder for the teacher; on the results it is missing (the API passes NOTE values only)."""
    assert gd.parse_cell("a", 20) == ("ABSENT", None)
    with pytest.raises(gd.GradeError):
        gd.parse_cell("d", 20)                                                                 # dispensé: removed (parent)
    with pytest.raises(gd.GradeError):
        gd.check("DISPENSE", None, 20, has_exam=True, period="P1")


def test_ties_share_the_place_and_the_next_one_skips():
    pupils = [{"student_id": str(i), "name": n, "sex": "M"} for i, n in enumerate("ABCD")]
    m = {"0": marks(5, 10, 5), "1": marks(8, 10, 2), "2": marks(9, 18, 9), "3": marks(1, 1, 1)}
    res = rs.class_results(LINES, "SEMESTRIEL", "P1", pupils, m)
    assert [(r.name, r.place) for r in res] == [("C", 1), ("A", 2), ("B", 2), ("D", 4)]


def test_application_mention_on_simple_periods_only_and_red_under_half():
    r = rs.PupilResult("1", "X", "F", "CLASSE", 31, 40, rs.percent(31, 40))
    assert rs.percent(31, 40) == Decimal("77.5") and rs.application(r, "P1") == "TB"
    assert rs.application(r, "EX1") == "" and rs.application(r, "TOT_S1") == ""
    assert rs.application(rs.PupilResult("1", "X", "F", "CLASSE", 32, 40, rs.percent(32, 40)), "P3") == "E"
    assert rs.is_red(9, 20) and not rs.is_red(10, 20) and not rs.is_red(None, 20)
    assert rs.percent(2, 3) == Decimal("66.7") and rs.percent(1, 0) is None


def test_results_route_is_wired_guarded_and_proven_in_ci():
    from pathlib import Path
    root = Path(__file__).resolve().parents[2]
    api = (root / "backend/src/edusync/modules/pedagogy/api/results.py").read_text(encoding="utf-8")
    assert "Depends(require_school_actor)" in api and "Depends(require_pedagogy)" in api and 'text(f"' not in api
    assert "is_titular" in api and "pedagogy.grades.read" in api                    # direction or titular only
    assert "pedagogy_results_router" in (root / "backend/src/edusync/bootstrap/app.py").read_text(encoding="utf-8")
    assert "tools/ci/pedagogy_results_postgres_integration.py" in (root / ".github/workflows/ci.yml").read_text(encoding="utf-8")


def test_points_sheet_uses_the_free_calibri_twin_with_its_licence():
    """Owner 2026-11-23: Carlito (OFL), metric twin of the paper's Calibri, embedded in the sheet."""
    import io
    from pathlib import Path
    from pypdf import PdfReader
    from edusync.modules.pedagogy.application.points_sheet import FONTS, points_sheet_pdf
    assert (FONTS / "OFL.txt").read_text(encoding="utf-8").startswith("Copyright 2013 The Carlito Project Authors")
    pdf = points_sheet_pdf(school_name="École", class_label="1re A", course_label="Français", year_label="2026-2027", teacher="", titular="",
                           section_word="SECONDAIRE", structure="SEMESTRIEL", line=rs.Line("FR", "Français", MX), pupils=[], with_marks=False)
    fonts = {str(f.get_object()["/BaseFont"]) for f in PdfReader(io.BytesIO(pdf)).pages[0]["/Resources"]["/Font"].values()}
    assert any("Carlito" in f for f in fonts) and not any("Helvetica" in f for f in fonts), fonts
    assert Path(FONTS).is_dir()


def test_points_sheet_business_rules_blank_stays_blank_no_total_red_failures():
    """Owner 2026-11-23: no « a » on the sheet (an empty cell); no total for a pupil with a blank — the teacher must give
    the missing mark first; failures written in red."""
    import io
    from pypdf import PdfReader
    from edusync.modules.pedagogy.application.points_sheet import points_sheet_pdf
    sem = {"P1": 20, "P2": 20, "EX1": 40, "P3": 20, "P4": 20, "EX2": 40, "P5": 0, "P6": 0, "EX3": 0}
    pupils = [{"name": "ZOLA", "marks": {"P1": 7, "EX1": 33, "P3": 11, "P4": 12, "EX2": 31}, "absent": {"P2": True}}]
    pdf = points_sheet_pdf(school_name="École", class_label="1re A", course_label="Français", year_label="2026-2027", teacher="", titular="",
                           section_word="SECONDAIRE", structure="SEMESTRIEL", line=rs.Line("FR", "Français", sem), pupils=pupils, with_marks=True)
    page = PdfReader(io.BytesIO(pdf)).pages[0]
    tokens = page.extract_text().split()
    assert "a" not in tokens and "Abs." not in tokens                          # the absence is an empty cell
    assert "54" in tokens                                                      # S2 complete: 11 + 12 + 31
    assert "40" not in tokens[tokens.index("ZOLA"):]                           # S1 has a blank: no TOT (7 + 33)
    assert "94" not in tokens and "134" not in tokens                          # and no TG
    stream = page.get_contents().get_data().decode("latin-1")
    assert ".752941 0 0 rg" in stream                                         # 7 / 20: written in red (#C00000)
