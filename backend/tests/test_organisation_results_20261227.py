"""The results of an organisation: one section and one period at a time, added up from each school's own palmarès."""
from datetime import date
from io import BytesIO
from uuid import uuid4

import pytest
from pypdf import PdfReader

from edusync.adapters.documents.organisation_results import results_pdf
from edusync.modules.organisations.application.schooling import ResultQueries
from edusync.modules.organisations.domain.members import RESPONSIBLE, OrganisationActor
from edusync.modules.organisations.domain.organisation import COORDINATION, PRIVATE
from edusync.modules.organisations.domain.policy import PUPIL_NAMES, RESULTS, Policy
from edusync.modules.organisations.domain.schooling import READ, Offer, SchoolOffers, choices
from edusync.modules.school_modules.domain.catalog import FINANCE, PEDAGOGY
from edusync.shared.application.errors import NotFound
from edusync.shared.domain.errors import RuleViolation

YEAR = {"id": uuid4(), "label": "2026-2027", "end_date": date(2027, 7, 1)}


def snapshot(*pupils):
    rows = [{"student_id": f"{n}", "name": n, "sex": "F", "status": "CLASSE", "total": p * 10, "maximum": 1000, "percent": f"{p}.0", "place": i, "missing": [], "success": p >= 50} for i, (n, p) in enumerate(pupils, 1)]
    return {"version": 1, "title": "", "year": "2026-2027", "date": "2027-01-10", "school": {"name": "", "address": "", "city": ""}, "class": "", "section": "", "titular": "", "statistics": {}, "results": rows}


class School:
    """What one school proclaimed: column → class label → its list; `rooms` gives level and option."""
    def __init__(self, rooms, lists, section="SECONDAIRE"):
        self.rooms, self.section_code = {label: (uuid4(), level, option) for label, level, option in rooms}, section
        self.held = {c: {self.rooms[label][0]: {"snapshot": snapshot(*p)} for label, p in by.items()} for c, by in lists.items()}

    def sections(self, year_id): return [{"code": self.section_code, "label": self.section_code, "official": self.section_code.title(), "rank": 20 if self.section_code == "PRIMAIRE" else 30, "classes": len(self.rooms), "structure": "SEMESTRIEL"}]
    def proclaimed(self, year_id): return {self.section_code: {c: len(by) for c, by in self.held.items()}}
    def classes(self, year_id, code): return [{"id": i, "label": label, "level": level, "option": option, "cycle": None, "structure": "SEMESTRIEL", "has_programme": True} for label, (i, level, option) in self.rooms.items()]
    def lists(self, year_id, column): return self.held.get(column, {})
    def decisions(self, year_id): return {}
    def rolls(self, year_id, code): return {i: [{"student_id": "x", "name": "X", "sex": "F", "left": None}] for i, _l, _o in self.rooms.values()}
    def titulars(self, year_id): return {}


GOOD = School([("4e A", "4e", "Pédagogie"), ("4e B", "4e", "Scientifique")], {"P1": {"4e A": [("ANNA", 80), ("BEN", 60)], "4e B": [("CELE", 70), ("DAN", 40)]}, "P2": {"4e A": [("ANNA", 99)]}})
WEAK = School([("4e", "4e", "Pédagogie"), ("3e", "3e", "Pédagogie")], {"P1": {"4e": [("EVE", 80), ("FAY", 30), ("GUY", 20), ("HUGO", 45)]}})
SILENT, SMALL = School([("4e", "4e", "Pédagogie")], {}), School([("1re", "1re", None)], {"P1": {"1re": [("IDA", 95)]}}, "PRIMAIRE")


def world(kind=PRIVATE, subjects=None, **more):
    policy = Policy.model(kind) if subjects is None else Policy(kind, frozenset(subjects))
    held = {"Bonne": GOOD, "Faible": WEAK, "Muette": SILENT, "Petite": SMALL, "Neuve": "NO_YEAR", "Cassée": "BROKEN", "Caisse seule": None, **more}
    rows = [{"id": uuid4(), "name": n, "code": n, "modules": (FINANCE,) if n == "Caisse seule" else (FINANCE, PEDAGOGY), "reader": r} for n, r in held.items()]

    class Portfolio:
        def schools(self, org, q=None): return rows
        def school(self, org, id): return next((r for r in rows if r["id"] == id), None)

    class Palmares:
        def each(self, schools, read, unreadable):
            assert all(PEDAGOGY in s["modules"] for s in schools)             # the others are never even asked
            return [unreadable(s) if s["reader"] == "BROKEN" else read(s, None, None) if s["reader"] == "NO_YEAR" else read(s, s["reader"], YEAR) for s in schools]
    actor = _actor(policy)
    return ResultQueries(Portfolio(), Palmares(), actor, date(2027, 2, 1)), {r["name"]: r["id"] for r in rows}


def _actor(policy):
    import dataclasses
    given = {"policy": policy, "role": RESPONSIBLE, "organisation_name": "Groupe Espoir"}
    return OrganisationActor(**{f.name: given.get(f.name, uuid4()) for f in dataclasses.fields(OrganisationActor)})


def words(pdf): return "\n".join(p.extract_text() for p in PdfReader(BytesIO(pdf)).pages)


def test_the_usual_period_is_the_one_most_schools_proclaimed():
    def of(*columns): return SchoolOffers(uuid4(), "", READ, (Offer("SECONDAIRE", "Secondaire", dict.fromkeys(columns, 1)),))
    assert choices([of("P1", "P2"), of("P1"), of("P1", "P2", "EX1")])[0].usual == "P1"
    assert choices([of("P1", "P2"), of("P1", "P2")])[0].usual == "P2"                 # as many: the latest
    assert choices([of("TG", "TOT_S1", "P3", "P1")])[0].columns == ("P1", "TOT_S1", "P3", "TG")
    assert choices([SchoolOffers(uuid4(), "", READ, (Offer("MATERNELLE", "Maternelle", {"TG": 1}),))]) == []


def test_schools_are_compared_on_the_same_section_and_period():
    d = world()[0].whole("SECONDAIRE", None)
    assert d["column"] == "P1" and [(x["label"], x["rate"], x["waiting_classes"]) for x in d["by_school"]] == [("Bonne", 75.0, 0), ("Faible", 25.0, 1)]
    assert (d["total"]["passed"], d["total"]["taking_part"], d["total"]["rate"], d["total"]["schools"]) == (4, 8, 50.0, 2)
    assert [(x["label"], x["rate"]) for x in d["by_level"]] == [("4e", 50.0)] and [y["label"] for y in d["by_level"][0]["detail"]] == ["Bonne", "Faible"]
    assert [(x["label"], x["rate"]) for x in d["by_option"]] == [("Pédagogie", 50.0), ("Scientifique", 50.0)]


def test_a_school_without_results_is_named_and_another_section_is_not_concerned():
    d = world()[0].whole("SECONDAIRE", "P1")
    assert {m["name"]: m["why"].split()[0] for m in d["missing"]} == {"Muette": "Résultats", "Neuve": "Aucune", "Cassée": "Résultats", "Caisse seule": "Cette"}
    assert [s["code"] for s in d["sections"]] == ["PRIMAIRE", "SECONDAIRE"] and [s["label"] for s in d["sections"]] == ["Primaire", "Secondaire"] and world()[0].whole("PRIMAIRE", None)["total"]["taking_part"] == 1


def test_the_best_of_all_schools_with_their_school_and_equals_together():
    d = world()[0].whole("SECONDAIRE", "P1")
    assert [(x["place"], x["name"], x["school"]) for x in d["best"]] == [(1, "ANNA", "Bonne"), (1, "EVE", "Faible"), (3, "CELE", "Bonne"), (4, "BEN", "Bonne")]
    assert {g["label"]: g["best"][0]["place"] for g in d["best_by_option"]} == {"Pédagogie": 1, "Scientifique": 1}


def test_no_name_leaves_without_the_right_to_the_names_and_nothing_without_the_results():
    read, ids = world(COORDINATION, {RESULTS})
    d = read.whole("SECONDAIRE", "P1")
    assert d["names"] is False and "best" not in d and "ANNA" not in str(d) + words(results_pdf(d)) and "ANNA" not in str(read.school(ids["Bonne"], None, None))
    closed, ids = world(COORDINATION, {PUPIL_NAMES})
    for ask in (lambda: closed.whole(None, None), lambda: closed.school(ids["Bonne"], None, None)):
        with pytest.raises(RuleViolation):
            ask()


def test_one_school_shows_its_classes_and_the_one_of_others_is_unknown():
    read, ids = world()
    d = read.school(ids["Faible"], None, None)
    assert [(x["label"], x["rate"], x["waiting_classes"]) for x in d["classes"]] == [("4e", 25.0, 0), ("3e", None, 1)] and d["missing"] is None
    assert read.school(ids["Muette"], None, None)["missing"] == "Résultats pas encore proclamés"
    with pytest.raises(NotFound):
        read.school(uuid4(), None, None)
    with pytest.raises(RuleViolation):
        read.school(ids["Caisse seule"], None, None)


def test_an_unknown_section_or_period_falls_back_and_nothing_at_all_is_said():
    assert (d := world()[0].whole("X", "ZZ"))["section"] == "PRIMAIRE" and d["column"] == "P1"
    read, _ = world(Bonne=SILENT, Faible=SILENT, Petite=SILENT)
    d = read.whole(None, None)
    assert d["column"] is None and d["total"]["rate"] is None and len(d["missing"]) == 7 and "Aucun résultat proclamé" in words(results_pdf(d))


def test_the_paper_says_the_same():
    read, ids = world()
    t = words(results_pdf(read.whole("SECONDAIRE", "P1")))
    assert all(w in t for w in ("Groupe Espoir", "Section : Secondaire · 1re période", "75,0 %", "Les meilleurs — Scientifique", "Non compté — Muette"))
    assert "Par classe" in words(results_pdf(read.school(ids["Bonne"], None, None)))
