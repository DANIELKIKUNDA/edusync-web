"""Palmarès of a section and best pupils: the rules, the reading, the papers."""
import io
from datetime import date
from decimal import Decimal
from uuid import uuid4

import pytest
from pypdf import PdfReader

from edusync.adapters.documents.honours_pdf import honour_roll_pdf, palmares_pdf
from edusync.modules.pedagogy.application.honours import HonoursQueries, shown
from edusync.modules.pedagogy.domain import honours as hn
from edusync.modules.pedagogy.domain.results import PupilResult
from edusync.shared.application.errors import NotFound
from edusync.shared.domain.errors import RuleViolation


def result(name, percent, place=1, status="CLASSE", sex="F"):
    p = Decimal(str(percent)) if percent is not None else None
    return PupilResult(name, name, sex, status, int(percent * 10) if percent is not None else None, 1000, p, place if p is not None else None, [] if p is not None else ["Anglais"], p is not None and p >= 50)


def on_roll(name, left=None, sex="F"): return {"student_id": name, "name": name, "sex": sex, "left": left}
def marked(label, *results, group="Sans option", column="TG", roll=(), first=(), second=()): return hn.marked_class(label, label, group, "M. TITULAIRE", column, results, roll, first, second, "2027-06-28")
def by_outcome(c): return {o: [p.name for p in c.of(o)] for o in hn.ORDER if c.of(o)}


def test_the_conseil_decides_before_the_percentage():
    first = [{"student_id": n, "decision": d, "repechage": courses} for n, d, courses in (("ANNA", "REUSSITE", []), ("BEN", "REPECHAGE", ["Anglais"]), ("CELE", "REPECHAGE", ["Physique"]), ("DAN", "ECHEC", []), ("EVE", "REPECHAGE", ["Chimie"]), ("GUY", "REUSSITE", []))]
    second = [{"student_id": "BEN", "decision": "A_REUSSI"}, {"student_id": "CELE", "decision": "A_ECHOUE"}]
    c = marked("4e", result("ANNA", 72), result("BEN", 61, 2), result("CELE", 55, 3), result("DAN", 52, 4), result("EVE", 51, 5), result("GUY", 48, 6), result("FAY", None, status="NON_CLASSE"), first=first, second=second,
               roll=[on_roll("ANNA"), on_roll("GONE", "ABANDON"), on_roll("MOVED", "TRANSFERRED")])
    assert by_outcome(c) == {hn.PASSED: ["ANNA", "GUY"], hn.PASSED_AFTER: ["BEN"], hn.WAITING: ["EVE"], hn.FAILED: ["CELE", "DAN"], hn.UNRANKED: ["FAY"], hn.LEFT: ["GONE"]}
    assert c.decided and c.of(hn.WAITING)[0].note == "Repêchage : Chimie"
    assert [p.mention for p in c.of(hn.PASSED)] == ["Très bien", ""]                 # let pass under 50 %: never called « Échec »


def test_during_the_year_the_deliberation_says_nothing():
    assert by_outcome(marked("4e", result("ANNA", 40), column="P1", first=[{"student_id": "ANNA", "decision": "REUSSITE"}])) == {hn.FAILED: ["ANNA"]}


def test_counts_add_up_and_name_their_base():
    t = marked("1re", result("A", 70), result("B", 40, 2, sex="M"), result("C", None, status="NON_CLASSE"), roll=[on_roll("D", "ABANDON", "M")]).counts
    assert (t["enrolled"]["total"], t["enrolled"]["girls"], t["enrolled"]["boys"], t["taking_part"]["total"]) == (4, 2, 2, 3)
    assert t["left"]["percent"] == Decimal("25.0") and t["passed"]["percent"] == Decimal("33.3") and t["enrolled"]["percent"] is None


def test_equals_share_the_place_and_the_last_place_is_never_cut():
    c = marked("A", *(result(f"P{i}", p) for i, p in enumerate((90, 80, 80, 70, 70, 60))))
    assert [(x.place, x.pupil.name) for x in hn.best([c], 3)] == [(1, "P0"), (2, "P1"), (2, "P2")]
    assert [x.place for x in hn.best([c], 4)] == [1, 2, 2, 4, 4]


def test_only_those_who_succeeded_at_once_are_among_the_best():
    c = marked("A", result("BEST", 95), result("OK", 60, 2), first=[{"student_id": "BEST", "decision": "REPECHAGE", "repechage": ["Anglais"]}], second=[{"student_id": "BEST", "decision": "A_REUSSI"}])
    assert [x.pupil.name for x in hn.best([c], 10)] == ["OK"]


def test_options_are_separated_only_when_there_are_several():
    a, b = marked("4e Péd", result("ANNA", 70), group="Pédagogie"), marked("4e Sc", result("BEN", 80), group="Scientifique")
    section = hn.Section("SECONDAIRE", "Secondaire", "TG", "SEMESTRIEL", (a, b))
    assert [(g, [x.pupil.name for x in found]) for g, found in section.best_by_group()] == [("Pédagogie", ["ANNA"]), ("Scientifique", ["BEN"])]
    assert [x.pupil.name for x in section.best()] == ["BEN", "ANNA"]
    assert hn.Section("PRIMAIRE", "Primaire", "TG", "TRIMESTRIEL", (a,)).best_by_group() == []
    assert (hn.group_of(None, "EB"), hn.group_of("Pédagogie", "HUMANITE")) == ("Éducation de base", "Pédagogie")


# ------------------------------------------------------------------------------------------------------------- the reading
YEAR = {"id": uuid4(), "label": "2026-2027", "end_date": date(2027, 7, 1)}
P1, P2, P3, M1 = uuid4(), uuid4(), uuid4(), uuid4()


def snapshot(*lines):
    return {"title": "", "year": "2026-2027", "date": "2027-06-28", "school": {"name": "É", "address": "", "city": ""}, "class": "x", "section": "Primaire", "titular": "Mme LUE", "statistics": {},
            "results": [{"student_id": n, "name": n, "sex": "F", "status": "CLASSE", "total": p * 10, "maximum": 1000, "percent": str(p), "place": i, "missing": [], "success": p >= 50} for i, (n, p) in enumerate(lines, 1)]}


class Reader:
    def sections(self, year_id): return [{"code": "MATERNELLE", "label": "Maternelle", "classes": 1, "structure": None}, {"code": "PRIMAIRE", "label": "Primaire", "classes": 3, "structure": "TRIMESTRIEL"}]
    def classes(self, year_id, code):
        rows = [(M1, "1re mat", False)] if code == "MATERNELLE" else [(P1, "1re", True), (P2, "2e", True), (P3, "3e", False)]
        return [{"id": i, "label": label, "level": label, "option": None, "cycle": None, "structure": None, "has_programme": p} for i, label, p in rows]
    def lists(self, year_id, column): return {P1: {"snapshot": snapshot(("ANNA", 80), ("BEN", 45))}} if column == "TG" else {}
    def decisions(self, year_id): return {}
    def rolls(self, year_id, code): return {M1: [on_roll("PETIT"), on_roll("PARTI", "ABANDON")]} if code == "MATERNELLE" else {c: [on_roll("X")] for c in (P1, P2, P3)}
    def titulars(self, year_id): return {P2: "u1", M1: "u2"}


class Names:
    def find(self, ids): return {"u1": "M. KABEYA", "u2": "Mme MWAMBA"}


def queries(today=date(2027, 6, 29)): return HonoursQueries(Reader(), Names(), YEAR, today)


def test_only_the_proclaimed_classes_are_counted_and_the_others_are_named():
    section = queries().section("PRIMAIRE", "TG")
    assert [(c.label, c.state) for c in section.classes] == [("1re", hn.READY), ("2e", hn.NOT_PROCLAIMED), ("3e", hn.NO_PROGRAMME)]
    assert section.counts["enrolled"]["total"] == 3 - 1                                 # X left no trace in the list and has not left the school
    out = shown(section, "2026-2027")
    assert [x["name"] for x in out["best"]] == ["ANNA"] and out["best"][0]["percent"] == "80,0" and out["groups"] == []
    assert [c["why"] for c in out["classes"]] == [None, "Résultats pas encore proclamés", "Programme pas encore en service"]


def test_the_maternelle_has_no_place_and_waits_for_the_end_of_the_year():
    section = queries().section("MATERNELLE", "TG")
    assert by_outcome(section.classes[0]) == {hn.LEFT: ["PARTI"], hn.FINISHED: ["PETIT"]} and section.best() == [] and section.classes[0].titular == "Mme MWAMBA"
    assert queries(date(2026, 12, 27)).section("MATERNELLE", "TG").classes[0].state == hn.NOT_OVER


def test_a_person_sees_the_sections_he_directs_and_a_wrong_period_is_refused():
    assert [s["code"] for s in queries().sections(frozenset({"PRIMAIRE"}))] == ["PRIMAIRE"]
    assert [[c["code"] for c in s["columns"]][-1] for s in queries().sections(None)] == ["TG", "TG"]
    with pytest.raises(RuleViolation): queries().section("PRIMAIRE", "TOT_S1")
    with pytest.raises(NotFound): queries().section("SECONDAIRE", "TG")


# -------------------------------------------------------------------------------------------------------------- the papers
SCHOOL = {"name": "C.S. MODÈLE", "city": "Lubumbashi", "educational_province": "HAUT-KATANGA 1", "commune": "Kampemba", "mineduc_code": "7-1"}


def read(pdf): return "\n".join(p.extract_text() for p in PdfReader(io.BytesIO(pdf)).pages)


def test_the_palmares_carries_the_state_the_synthesis_and_every_pupil():
    text = read(palmares_pdf(SCHOOL, queries().section("PRIMAIRE", "TG"), "2026-2027", "Directeur : M. ILUNGA", date(2027, 6, 29)))
    for word in ("RÉPUBLIQUE DÉMOCRATIQUE DU CONGO", "NOUVELLE CITOYENNETÉ", "PALMARÈS DE FIN D'ANNÉE", "SECTION PRIMAIRE", "HAUT-KATANGA 1", "ANNA", "BEN", "pas encore proclamés", "Mme LUE", "M. ILUNGA", "29/06/2027"):
        assert word in text, word


def test_the_tableau_dhonneur_never_names_a_pupil_who_failed():
    text = read(honour_roll_pdf(SCHOOL, queries().section("PRIMAIRE", "TG"), "2026-2027", "Directeur : M. ILUNGA", date(2027, 6, 29)))
    assert "TABLEAU D’HONNEUR DE FIN D'ANNÉE" in text and "ANNA" in text and "BEN" not in text


def test_the_maternelle_paper_gives_no_percentage_of_marks():
    text = read(palmares_pdf(SCHOOL, queries().section("MATERNELLE", "TG"), "2026-2027", "Directrice : Mme X", date(2027, 6, 29)))
    assert "PETIT" in text and "Taux de réussite" not in text and "Non classés" not in text
