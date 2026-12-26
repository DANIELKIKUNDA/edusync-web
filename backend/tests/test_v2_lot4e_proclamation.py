"""V2 lot 4e — the class « LISTE DE PROCLAMATION DES RÉSULTATS » and the section « SYNTHÈSE DES RÉSULTATS » (parent
PROCL-TPL-01 / SYN-TPL-01; owner 2026-11-26: « pour la proclamation et synthèse tu peux lire attentivement le père »)."""
import io

from pypdf import PdfReader

from edusync.adapters.documents import proclamation_pdf as pp
from edusync.modules.pedagogy.domain import proclamation as pc
from edusync.modules.pedagogy.domain import results as rs

LINES = [rs.Line("FRANCAIS", "Français", {"P1": 20}), rs.Line("MATH", "Mathématiques", {"P1": 20})]
PUPILS = [{"student_id": "a", "name": "AMANI Grâce", "sex": "F"}, {"student_id": "b", "name": "BAHATI Paul", "sex": "M"},
          {"student_id": "c", "name": "CIZA Jean", "sex": "M"}, {"student_id": "d", "name": "DUNIA Ruth", "sex": "F", "left": "ABANDON"}]
MARKS = {"a": {"FRANCAIS": {"P1": 18}, "MATH": {"P1": 16}}, "b": {"FRANCAIS": {"P1": 6}, "MATH": {"P1": 8}}, "c": {"FRANCAIS": {"P1": 12}}}


def _text(pdf: bytes) -> str:
    return "\n".join(p.extract_text() for p in PdfReader(io.BytesIO(pdf)).pages)


def test_titles_follow_the_column():
    assert pc.column_title("P1", "SEMESTRIEL") == "DE LA 1ère PÉRIODE" and pc.column_title("TOT_S2", "SEMESTRIEL") == "DU 2e SEMESTRE"
    assert pc.column_title("EX3", "TRIMESTRIEL") == "DE L'EXAMEN DU 3e TRIMESTRE" and pc.column_title("TOT_T1", "TRIMESTRIEL") == "DU 1er TRIMESTRE"
    assert pc.column_title("TG", "SEMESTRIEL") == "DE FIN D'ANNÉE" and pc.place_text(1) == ("1", "ère") and pc.place_text(12) == ("12", "ème")


def test_the_class_list_ranks_lists_the_non_classes_and_keeps_the_abandon_out():
    res = rs.class_results(LINES, "SEMESTRIEL", "P1", PUPILS, MARKS)
    stats = rs.statistics(res)
    pdf = pp.proclamation_pdf(pc.Letterhead(name="Complexe Les Bâtisseurs", address="26, av. du Collège", city="Lubumbashi"),
                              pc.ClassProclamation("1re CG A", "Secondaire", "MUKENDI Jean", res, stats), pc.column_title("P1", "SEMESTRIEL"), "2026-2027")
    text = _text(pdf)
    assert "LISTE DE PROCLAMATION DES RÉSULTATS DE LA 1ère PÉRIODE" in text and "COMPLEXE LES BÂTISSEURS" in text and "VILLE DE LUBUMBASHI" in text
    assert "MUKENDI Jean" in text and "2026-2027" in text and "Fait à Lubumbashi" in text
    assert text.index("AMANI Grâce") < text.index("BAHATI Paul") < text.index("NON CLASSÉS") < text.index("CIZA Jean")
    assert "85,0 %" in text and "35,0 %" in text and "Excellent" in text and "Échec" in text and "Mathématiques" in text   # NC motive
    assert "DUNIA" not in text                                                                   # an abandon: counted, never listed
    assert stats["inscrits"]["T"] == 4 and stats["abandons"]["T"] == 1 and stats["non_classes"]["T"] == 1


def test_the_section_synthesis_adds_the_classes_and_recomputes_the_percentages():
    stats = rs.statistics(rs.class_results(LINES, "SEMESTRIEL", "P1", PUPILS, MARKS))
    total = pc.sum_statistics([stats, stats])
    assert total["inscrits"]["T"] == 8 and total["participants"]["F"] == 2 and total["reussite"]["percent"] == rs.percent(2, 6)
    text = _text(pp.synthesis_pdf(pc.Letterhead(name="E", city="Lubumbashi"), "Secondaire", "2026-2027", "DU 1er SEMESTRE",
                                  [("7e A", stats), ("8e A", stats)], total, "Préfet des études : KALUME Joseph"))
    assert "SYNTHÈSE DES RÉSULTATS DU 1er SEMESTRE" in text and "1.  SYNTHÈSE GLOBALE" in text and "2.  SYNTHÈSE PAR CLASSES" in text
    assert "7e A" in text and "8e A" in text and "TG" in text and "Préfet des études : KALUME Joseph" in text and "Année scolaire" in text


def test_the_archived_list_gives_back_the_same_document():
    """Lot 4g: « une fois la proclamation passée on n'y revient plus » — the archive, not today's marks, prints it again."""
    import json
    from datetime import date
    res = rs.class_results(LINES, "SEMESTRIEL", "P1", PUPILS, MARKS)
    doc = pc.ClassProclamation("1re CG A", "Secondaire", "MUKENDI Jean", res, rs.statistics(res))
    school = pc.Letterhead(name="E", address="26, av.", city="Lubumbashi")
    first = pp.proclamation_pdf(school, doc, "DE LA 1ère PÉRIODE", "2026-2027", date(2026, 11, 26))
    snap = json.loads(json.dumps(pc.to_snapshot(doc, "DE LA 1ère PÉRIODE", "2026-2027", school, date(2026, 11, 26))))   # through JSON, as stored
    assert _text(pp.from_snapshot(snap)) == _text(first) and all(r["name"] != "DUNIA Ruth" for r in snap["results"])


def test_the_observation_is_the_mention_of_the_percentage():
    """Owner 2026-11-26 (option 2): the scale of the bulletin's « Application »; under 50 %: Échec."""
    from decimal import Decimal
    marks = {"80": "Excellent", "79.9": "Très bien", "70": "Très bien", "60": "Bien", "50": "Assez bien", "49.9": "Échec", "0": "Échec"}
    assert all(pc.observation(Decimal(k)) == v for k, v in marks.items()) and pc.observation(None) == ""
