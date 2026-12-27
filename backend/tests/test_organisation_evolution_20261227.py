"""This year beside last year: what is compared, what is named, who is expected back. No database here."""
from dataclasses import fields
from datetime import date
from io import BytesIO
from uuid import uuid4

import pytest
from pypdf import PdfReader

from edusync.adapters.documents.organisation_evolution import evolution_pdf
from edusync.modules.effectifs.domain.models import FGT
from edusync.modules.organisations.application.evolution import EvolutionQueries
from edusync.modules.organisations.domain.evolution import Evolution, LevelCount, SchoolEvolution, SchoolYear, proclaimed_both, same_day, year_before
from edusync.modules.organisations.domain.figures import Heading
from edusync.modules.organisations.domain.members import RESPONSIBLE, OrganisationActor
from edusync.modules.organisations.domain.organisation import COORDINATION, PRIVATE
from edusync.modules.organisations.domain.policy import HEADCOUNTS, Policy
from edusync.modules.organisations.domain.schooling import Offer
from edusync.modules.school_modules.domain.catalog import FINANCE, PEDAGOGY
from edusync.shared.application.errors import NotFound
from edusync.shared.domain.errors import RuleViolation

NOW, LAST = SchoolYear(uuid4(), "2026-2027", date(2026, 9, 1), date(2027, 7, 2)), SchoolYear(uuid4(), "2025-2026", date(2025, 9, 3), date(2026, 7, 2))
OLD = SchoolYear(uuid4(), "2024-2025", date(2024, 9, 2), date(2025, 7, 2))
TODAY = date(2026, 12, 27)
PRIMARY = Heading("PRIMAIRE", "Primaire", 20)
P5, P6 = Heading("P5", "5e primaire", 150), Heading("P6", "6e primaire", 160)


def count(level, girls, boys, by_day=0, left=0, still=0, in_both=0, still_in_both=0): return LevelCount(PRIMARY, level, FGT(girls, boys, girls + boys), by_day, left, still, in_both, still_in_both)


GROWS = ([count(P5, 20, 20, 1, 1, in_both=10), count(P6, 15, 15, in_both=28)], [count(P5, 10, 22, 1, 2, 30, 28, 28), count(P6, 15, 15, 0, 1, 29, 0, 0)])
FALLS = ([count(P5, 20, 20, 6, 6, in_both=5), count(P6, 10, 10, in_both=20)], [count(P5, 30, 30, 2, 9, 50, 20, 20), count(P6, 20, 20, 0, 0, 40, 0, 0)])


class Book:
    honours = None

    def __init__(self, sides, years=(NOW, LAST, OLD)): self.sides, self._years, self.asked = sides, list(years), []
    def years(self): return (self._years[0] if self._years else None), self._years

    def levels(self, year_id, *, other, until):
        self.asked.append((year_id, until)); return self.sides[0 if year_id == NOW.id else 1]


BOOKS = {"Grandit": Book(GROWS), "Baisse": Book(FALLS), "Nouvelle": Book(GROWS, (NOW,)), "Sans année": Book(GROWS, ()), "Vide avant": Book((GROWS[0], [])), "Cassée": None}


def queries(kind=PRIVATE, policy=None):
    rows = [{"id": uuid4(), "name": n, "modules": (FINANCE, PEDAGOGY)} for n in BOOKS]

    class Portfolio:
        def schools(self, org, q=None): return rows
        def school(self, org, id): return next((r for r in rows if r["id"] == id), None)

    class Years:
        def each(self, schools, read, unreadable): return [read(s, BOOKS[s["name"]]) if BOOKS[s["name"]] else unreadable(s) for s in schools]
    given = {"policy": policy or Policy.model(kind), "role": RESPONSIBLE, "organisation_name": "Groupe Espoir"}
    return EvolutionQueries(Portfolio(), Years(), OrganisationActor(**{f.name: given.get(f.name, uuid4()) for f in fields(OrganisationActor)}), TODAY), rows


def test_last_year_is_the_one_just_before_never_an_older_one():
    assert year_before([OLD, NOW, LAST], NOW) is LAST and year_before([OLD, NOW], NOW) is None and year_before([NOW], NOW) is None


def test_the_dropouts_are_compared_at_the_same_day_of_the_school_year():
    assert same_day(TODAY, NOW, LAST) == date(2025, 12, 29)                       # 117 days after the first day of school, both years
    assert same_day(date(2026, 8, 1), NOW, LAST) == LAST.start and same_day(date(2027, 7, 30), NOW, LAST) == LAST.end
    read, rows = queries(); read.whole()
    assert set(BOOKS["Grandit"].asked) == {(NOW.id, TODAY), (LAST.id, date(2025, 12, 29))}


def test_only_the_schools_with_both_years_are_added_up_and_the_worst_comes_first():
    d = queries()[0].whole()
    assert [(x["label"], x["pupils_last"], x["pupils"], x["difference"], x["growth"], x["shrinking"]) for x in d["by_school"]] == [("Baisse", 100, 60, -40, -40.0, True), ("Grandit", 62, 70, 8, 12.9, False)]
    assert (d["total"]["pupils"], d["total"]["pupils_last"], d["schools"], d["years"]) == (130, 162, 6, [{"last": "2025-2026", "now": "2026-2027"}])
    assert {m["name"]: m["why"] for m in d["missing"]} == {"Nouvelle": "Pas d’année précédente dans EduSync", "Sans année": "Aucune année scolaire en cours",
                                                           "Vide avant": "Pas d’année précédente dans EduSync", "Cassée": "Chiffres illisibles pour le moment"}


def test_the_last_class_of_the_school_is_not_expected_back():
    line = next(x for x in queries()[0].whole()["by_school"] if x["label"] == "Baisse")
    assert (line["expected"], line["back"], line["not_back"], line["back_rate"], line["new"]) == (50, 20, 30, 40.0, 35)      # the 40 of the 6e have no 7e here
    assert (line["dropouts"], line["dropouts_same_day"], line["dropouts_last_year"], line["dropout_rate"]) == (6, 2, 9, 10.0)


def test_nobody_last_year_gives_no_percentage_and_few_pupils_no_alert():
    small = SchoolEvolution.read(uuid4(), "Petite", NOW, LAST, [count(P5, 1, 1), count(P6, 3, 0)], [count(P5, 4, 4)])
    levels = {x.label: x for x in Evolution((small,)).by_level()}
    assert levels["6e primaire"].growth is None and levels["5e primaire"].growth == -75.0 and not levels["5e primaire"].shrinking


def test_movements_stay_closed_when_the_policy_closes_them():
    closed = Policy(PRIVATE, frozenset({HEADCOUNTS}))
    d = queries(policy=closed)[0].whole()
    assert d["total"]["difference"] == -32 and not {"dropouts", "back", "new", "not_back"} & set(d["total"]) and "Pas revenus" not in PdfReader(BytesIO(evolution_pdf(d))).pages[0].extract_text()


def test_one_school_another_organisation_and_the_results_right():
    read, rows = queries()
    d = read.school(rows[1]["id"])
    assert d["school"]["name"] == "Baisse" and d["missing"] is None and [x["label"] for x in d["by_level"]] == ["5e primaire", "6e primaire"]
    assert read.school(rows[2]["id"])["missing"].startswith("Pas d’année")
    with pytest.raises(NotFound):
        read.school(uuid4())
    with pytest.raises(RuleViolation):
        queries(COORDINATION)[0].results(None, None, None)


def test_only_a_period_proclaimed_in_both_years_is_offered():
    both = proclaimed_both(uuid4(), "A", [Offer("PRIMAIRE", "Primaire", {"P1": 3, "TG": 1})], [Offer("PRIMAIRE", "Primaire", {"P1": 2, "TG": 0})])
    assert both.offers[0].proclaimed == {"P1": 3}


def test_the_sheet_says_what_the_screen_says():
    text = "".join(p.extract_text() for p in PdfReader(BytesIO(evolution_pdf(queries()[0].whole()))).pages)
    assert all(x in text for x in ("2025-2026 et 2026-2027", "Baisse", "-40", "Pas revenus", "Non comparé", "Nouvelle"))
