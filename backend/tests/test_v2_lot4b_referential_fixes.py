"""V2 lot 4b — the referential checked against the official MINEDUC 2024-2025 bulletins (owner, 2026-11-23: « pour le
contrôle n'est pas un cours »). tools/ci/pedagogy_results_postgres_integration.py proves the migration on programmes
adopted before the correction (fake course removed, grade never deleted, missing course added once)."""
from pathlib import Path

from edusync.modules.pedagogy.domain.referential import load

ROOT = Path(__file__).resolve().parents[2]
REF = load()
LINES = {p["class"]: [l["course"] for l in sorted(p["lines"], key=lambda l: l["order"])] for p in REF.programmes}
BULLETIN_WORDS = {"POUR_LE_CONTROLE", "OBT", "MAX", "O_D_T", "R_D_M", "T_H_P"}


def test_no_word_of_the_bulletin_is_a_course_any_more():
    assert not BULLETIN_WORDS & {c["code"] for c in REF.courses}
    assert not any(BULLETIN_WORDS & set(courses) for courses in LINES.values())


def test_courses_of_the_official_pages_are_there_at_their_place():
    for cls in ("1HYDRO", "2HYDRO", "3HYDRO"):
        assert LINES[cls][-1] == "TRAVAUX_PRATIQUES"
    assert LINES["2NOR"][-2:] == ["TRAVAUX_PRATIQUES", "STAGE"]
    assert LINES["4MEN"][:4] == ["RELIGION", "EDUCATION_A_LA_VIE", "EDUCATION_CIVIQUE_ET_MORALE", "ACTUALITES"]
    assert LINES["1HP"][LINES["1HP"].index("TRAVAUX_MUSICALE_ECRITURE") + 1] == "CHIMIE"
    assert LINES["4ELEC"][LINES["4ELEC"].index("APPLICATION_ELECTRIQUE") + 1] == "AUTOMATION"
    for cls in ("1TCC", "2TCC"):
        assert LINES[cls][LINES[cls].index("TRAVAUX_MENAGERS") + 1] == "COUPE"
    tp = next(l for p in REF.programmes if p["class"] == "1HYDRO" for l in p["lines"] if l["course"] == "TRAVAUX_PRATIQUES")
    assert tp["exam"] is False and tp["max"][:6] == [100, 100, 0, 100, 100, 0]
    for p in REF.programmes:                                                   # orders stay 1, 2, 3… in every programme
        assert sorted(l["order"] for l in p["lines"]) == list(range(1, len(p["lines"]) + 1)), p["class"]


def test_schools_programmes_are_corrected_once_and_grades_are_kept():
    mig = (ROOT / "backend/migrations/0128_pedagogy_referential_fixes.sql").read_text(encoding="utf-8")
    assert "NOT EXISTS (SELECT 1 FROM pedagogy_referential_fixes f" in mig                  # once per programme
    assert "KEPT_GRADES" in mig and "DELETE FROM pedagogy_grades" not in mig                 # a grade is never deleted
    assert (ROOT / "backend/migrations/rollback/0128_pedagogy_referential_fixes.sql").exists()
    assert "0128_pedagogy_referential_fixes" in (ROOT / "backend/scripts/provision_database.py").read_text(encoding="utf-8")
    log = (ROOT / "backend/src/edusync/modules/pedagogy/reference/MINEDUC-2024-2025-V2/CORRECTIONS.md").read_text(encoding="utf-8")
    assert "Pour le contrôle" in log and "le bulletin officiel fait foi" in log
