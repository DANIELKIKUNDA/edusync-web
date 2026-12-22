"""V2 lot 3c — comfort (owner, 2026-11-22: « qu'est-ce que tu peux encore ajouter pour avoir encore plus de facilité ? »).
tools/ci/pedagogy_grades_postgres_integration.py proves the routes over real HTTP + PostgreSQL (sheet PDF, who has not
finished, reminders manual and automatic, group conduct report)."""
import io
from pathlib import Path

from pypdf import PdfReader

from edusync.modules.pedagogy.application.followup import COLUMN, REMIND_DAYS_BEFORE_END
from edusync.modules.pedagogy.application.points_sheet import points_sheet_pdf
from edusync.modules.pedagogy.domain import results as rs
from _adapter_calls import with_called_methods

ROOT = Path(__file__).resolve().parents[2]
SEM = {"P1": 20, "P2": 20, "EX1": 40, "P3": 20, "P4": 20, "EX2": 40, "P5": 0, "P6": 0, "EX3": 0}


def _text(pdf: bytes) -> str:
    return "".join(p.extract_text() for p in PdfReader(io.BytesIO(pdf)).pages)


def test_printable_sheet_is_the_parents_fiche_des_points_whole_year():
    """Lot 4: the lot 3c sheet was replaced by the validated paper model (FICHE DES POINTS, whole year, MAXIMA row)."""
    pupils = [{"name": "KABILA Jean", "marks": {"P1": 14, "P2": 9, "EX1": 30}, "absent": {}},
              {"name": "MBUYI Anne", "marks": {"P1": 12}, "absent": {"P2": True}}]
    args = dict(school_name="École Test", class_label="1re A", course_label="Français", year_label="2026-2027", teacher="MWAMBA K.",
                titular="ILUNGA M.", section_word="SECONDAIRE", structure="SEMESTRIEL", line=rs.Line("FR", "Français", SEM), pupils=pupils)
    empty, full = points_sheet_pdf(**args, with_marks=False), points_sheet_pdf(**args, with_marks=True)
    text = _text(empty)
    assert empty[:5] == b"%PDF-" and "FICHE DES POINTS" in text and "MAXIMA" in text and "NOMS POST-NOMS ET PRENOM" in text
    for word in ("CLASSE :", "PROF :", "COURS :", "TITULAIRE :", "ANNEE SCOLAIRE :", "SECTION :", "SECONDAIRE", "TG", "160"):
        assert word in text, word
    assert "53" not in text                                                       # an empty sheet stays empty
    ftext = _text(full)
    assert "53" in ftext                                                          # TOT S1 = 14 + 9 + 30, computed
    assert " " not in ftext and " " not in ftext                     # standard PDF characters only
    pri = _text(points_sheet_pdf(**{**args, "structure": "TRIMESTRIEL", "section_word": "PRIMAIRE",
                                    "line": rs.Line("FR", "Français", {k: 10 if k[0] == "P" else 20 for k in rs.SIMPLE})}, with_marks=False))
    assert "PRIMAIRE" in pri and pri.count("EXAM") == 3 and pri.count("TOT") == 3 and "120" in pri


def test_reminders_and_offline_sheets_wiring():
    assert REMIND_DAYS_BEFORE_END == 3 and set(COLUMN) == {"P1", "P2", "EX1", "P3", "P4", "EX2", "P5", "P6", "EX3"}
    sup = (ROOT / "backend/src/edusync/modules/alerts/application/supervision.py").read_text(encoding="utf-8")
    assert "automatic_reminders(conn, sid)" in sup and "module_code='ACADEMIC'" in with_called_methods(sup)        # only schools with the module
    followup = (ROOT / "backend/src/edusync/modules/pedagogy/application/followup.py").read_text(encoding="utf-8")
    assert "created_at > now() - interval '1 day'" in (ROOT / "backend/src/edusync/adapters/postgres_pedagogy_followup.py").read_text(encoding="utf-8")                               # never twice the same day
    cache = (ROOT / "frontend/src/pedagogy_cache.ts").read_text(encoding="utf-8")
    assert "s.scope === outboxScope()" in cache and "token" not in cache.split("type Store")[1].split("}")[0]
    outbox = (ROOT / "frontend/src/offline/outbox.ts").read_text(encoding="utf-8")
    assert "pedagogy\\/conduct\\/facts\\/batch" in outbox
    conduct = (ROOT / "backend/src/edusync/modules/pedagogy/api/conduct_facts.py").read_text(encoding="utf-8")
    assert "rien n’a été enregistré" in conduct                                              # group report: all or nothing
