"""V2 — the 4e des humanités scientifiques (owner 2026-11-28, photo of the State's 2025-2026 bulletin): its programme and
its page, built on the 3e scientifique page (same shape), with the « EXAMEN D'ETAT » panel and no repêchage."""
import io

from pypdf import PdfReader

from edusync.modules.pedagogy.application import bulletin_pdf as bp
from test_v2_lot4b_bulletins import _lines

PHOTO = {  # course → maximum of a period, as printed on the State's bulletin
    "ALGEBRE_STAT_ET_ANALY": 30, "GEOMETRIE": 20, "PROBABILITES": 10, "DESSIN_SCIENTIFIQUE": 10,
    "BIOLOGIE_GENERALE": 30, "ECOLOGIE": 20, "GEOLOGIE_EVOLUTION": 10,
    "CHIMIE": 30, "PHYSIQUE": 30, "TECHNOLOGIES_DE_L_INFORMATION_ET_DE_LA_COMMUNICATION_TIC": 10,
    "FRANCAIS": 30, "ANGLAIS": 30,
    "RELIGION": 10, "EDUCATION_A_LA_VIE": 10, "EDUCATION_CIVIQUE_ET_MORALE": 10, "GEOGRAPHIE": 20, "HISTOIRE": 20, "PHILOSOPHIE": 20,
    "EDUCATION_PHYSIQUE_ET_SPORTIVE": 10,
}


def test_the_4sc_programme_is_the_one_of_the_photo_exam_twice_the_period():
    lines = _lines("4SC")
    assert [l.course_code for l in lines] == list(PHOTO)
    for l in lines:
        assert l.maxima["P1"] == l.maxima["P2"] == l.maxima["P3"] == l.maxima["P4"] == PHOTO[l.course_code]
        assert l.maxima["EX1"] == l.maxima["EX2"] == 2 * PHOTO[l.course_code]
    assert sum(PHOTO.values()) == 360


def test_the_4sc_page_is_printed_as_it_is_a_finalist_page_without_repechage():
    page = bp.layout_for("4SC")
    assert page["key"] == "derived:4SC" and page["finalist"] and page["family"] == "SEM_DOMAINS"
    assert bp.plan(page, "4SC", _lines("4SC"), None) == "AS_IS"
    assert not page.get("footer") and bp.rep_percent_x(page) is None
    lines = _lines("4SC")
    pupil = bp.PupilBulletin(name="ELEVE TEST", decision="REPECHAGE", repechage_courses=["Physique"],
                             marks={l.course_code: {"P1": 1} for l in lines})
    text = PdfReader(io.BytesIO(bp.bulletins_pdf("4SC", lines, bp.SchoolHeader(), [pupil], "2025-2026"))).pages[0].extract_text()
    for words in ("EXAMEN D’ETAT", "RESULTAT FINAL", "Code du Centre", "IMPRIGE/P.S/016", "Probabilités", "Ecologie",
                  "Géologie / Evolution", "Philosophie", "2025 - 2026"):
        assert words in text, words
    assert "Physique," not in text                                                   # nothing of a repêchage on a 4e
