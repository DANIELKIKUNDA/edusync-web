"""V2 — the end of the year on the State's page (owner 2026-11-28): « EXAMEN DE REPÊCHAGE  % | SIGN. PROF. », the line
« L'élève ne pourra passer … un examen de repêchage en ……… », « passe / double », « (1) Biffer la mention inutile »."""
import io

import pytest
from pypdf import PdfReader

from edusync.modules.pedagogy.api.deliberations import repechage_allowed
from edusync.modules.pedagogy.application import bulletin_pdf as bp
from test_v2_lot4b_bulletins import _lines


def _text(cls: str, **kw) -> str:
    lines = _lines(cls)
    pupil = bp.PupilBulletin(name="ELEVE TEST", marks={l.course_code: {"P1": 1} for l in lines}, **kw)
    return PdfReader(io.BytesIO(bp.bulletins_pdf(cls, lines, bp.SchoolHeader(name="Ecole"), [pupil]))).pages[0].extract_text()


def test_every_page_that_has_the_decision_lines_is_measured():
    for key, page in bp.layouts()["pages"].items():
        foot = page.get("footer", {})
        if page.get("finalist") or key == "mineduc:83":       # 4e (Examen d'État) and 2e normale (jury): no repêchage line
            continue
        if page["family"] == "PRI_TRIM":
            assert {"passe_line", "double_line"} <= set(foot) and "rep_line" not in foot, key     # no repêchage at the primary
            continue
        assert {"passe_box", "double_box"} <= set(foot), key
        if key != "mineduc:8":                                                                   # 8e EB: decision of the jury
            assert {"rep_line", "rep_slots", "passe_line", "double_line"} <= set(foot) and foot["rep_slots"], key
            assert all(s[2] < foot["passe_line"][2] for s in foot["rep_slots"]), key            # never the « Fait à … » dots
        assert bp.rep_percent_x(page) is not None, key                                         # the « % » cell exists


def test_repechage_percent_and_courses_are_written_on_the_official_page():
    code = [l for l in _lines("1AG") if l.calculable][0].course_code
    text = _text("1AG", decision="REPECHAGE", repechage={code: 47}, repechage_courses=["Mathématiques", "Français"])
    assert "47" in text and "Mathématiques, Français" in text


def test_nothing_is_written_before_the_deliberation_nor_on_a_4e_page():
    assert "Mathématiques, Français" not in _text("1AG", repechage_courses=["Mathématiques", "Français"])            # no decision yet
    assert "Mathématiques, Français" not in _text("4AG", decision="REPECHAGE", repechage_courses=["Mathématiques", "Français"])


def test_long_course_lists_continue_on_the_next_dotted_line():
    many = [f"Cours numéro {n}" for n in range(12)]
    text = _text("1AG", decision="REPECHAGE", repechage_courses=many)
    assert "Cours numéro 0" in text and "Cours numéro 11" in text


def test_the_3e_scientifique_page_says_esthetique_not_the_sociologie_misprinted_by_the_state():
    """Owner 2026-11-28: the State's 3SC page repeats « Sociologie africaine » of the 2e: the course is « Esthétique »."""
    page = bp.layout_for("3SC")
    assert bp.label_fixes(page) == {"ESTHETIQUE": "Esthétique"}
    assert "Esthétique" in _text("3SC")


# owner 2026-12-14 — the line « L'élève ne pourra passer … examen de repêchage en » is never struck; the « EXAMEN D'ETAT »
# frame of the 4e shows the E13 (points | general maximum, %) and the code of the centre typed once for the class
class _Pen:
    """Records the strokes of the end of the year."""
    def __init__(self):
        self.lines = []

    def line(self, x0, y0, x1, y1):
        self.lines.append((round(x0, 1), round(y0, 1)))

    def __getattr__(self, name):
        return lambda *a, **k: None


def test_the_repechage_line_is_never_struck_only_the_useless_mention():
    lay = bp.layout_for("1AG")
    H, foot = lay["size"][1], lay["footer"]
    for decision, struck in (("PASSE", "double_line"), ("DOUBLE", "passe_line")):
        pen = _Pen()
        bp._decision(pen, H, lay, bp.PupilBulletin(name="X", decision=decision))
        assert (round(foot[struck][0] - 1, 1), round(H - foot[struck][2], 1)) in pen.lines, decision
        assert (round(foot["rep_line"][0] - 1, 1), round(H - foot["rep_line"][2], 1)) not in pen.lines, decision


FINALISTS = sorted(p["classes"][0] for p in bp.layouts()["pages"].values() if p.get("finalist"))


def test_no_4e_has_a_repechage_at_the_deliberation():
    assert len(FINALISTS) == 30
    assert not any(repechage_allowed(cls, "HUMANITE") for cls in FINALISTS)


@pytest.mark.parametrize("cls", FINALISTS)
def test_every_4e_page_has_the_same_examen_d_etat_frame_and_no_repechage(cls):
    """Owner 2026-12-20: « pas de repêchage en 4e sur tous les bulletins … la partie exetat doit être identique »."""
    text = " ".join(_text(cls, exetat=(1158, 1680, 69), centre_code="40213").split())
    plain = text.upper().replace("Ê", "E").replace("É", "E")
    assert "REPECHAGE" not in plain and "DOUBLE LA CLASSE" not in plain and "PASSE DANS LA CLASSE" not in plain
    assert plain.count("EXAMEN D’ETAT") == 1 and "EXAMEN D'ETAT" not in plain     # the printed one is gone, ours is drawn once
    for words in ("M.EC", "Pour le contrôle", "du Chef de Centre", "Code du Centre", "RESULTAT FINAL", "Diplôme (1)", "Pour témoignage", "1158", "1680", "69"):
        assert words in text, words


@pytest.mark.parametrize("cls", ["4CG", "4SC", "4TCC"])
def test_the_examen_d_etat_frame_shows_the_e13_and_the_code_of_the_centre(cls):
    text = _text(cls, exetat=(1158, 1680, 69), centre_code="40213")
    assert "1158" in text and "1680" in text and "69" in text
    assert all(ch in text for ch in "40213")
    empty = _text(cls)
    assert "1158" not in empty
