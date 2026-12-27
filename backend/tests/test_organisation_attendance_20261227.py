"""The calls of an organisation, one month at a time: what counts, what is named, who may read. No database here."""
from dataclasses import fields
from datetime import date
from io import BytesIO
from uuid import uuid4

import pytest
from pypdf import PdfReader

from edusync.adapters.documents.organisation_attendance import attendance_pdf
from edusync.modules.attendance.domain.averages import Tally
from edusync.modules.organisations.application.attendance import AttendanceFigures
from edusync.modules.organisations.domain.attendance import Attendance, ClassCalls, Month, SchoolCalls, months_since
from edusync.modules.organisations.domain.figures import NO_LEVEL, UNREADABLE, Heading
from edusync.modules.organisations.domain.members import RESPONSIBLE, OrganisationActor
from edusync.modules.organisations.domain.organisation import COORDINATION, PRIVATE
from edusync.modules.organisations.domain.policy import Policy
from edusync.modules.school_modules.domain.catalog import FINANCE, PEDAGOGY
from edusync.shared.application.errors import NotFound
from edusync.shared.domain.errors import RuleViolation

TODAY, START = date(2027, 1, 20), date(2026, 9, 1)
PRIMARY, NURSERY = Heading("PRIMAIRE", "Primaire", 20), Heading("MATERNELLE", "Maternelle", 10)


def room(label, section, rolls, called, absent, late=0, missing=0, unjustified=0): return ClassCalls(uuid4(), label, section, NO_LEVEL, Tally(rolls, called, absent, late), missing, unjustified)
def school(name, *rooms, open_days=10): return SchoolCalls.read(uuid4(), name, START, open_days, rooms)


CALM = school("Calme", room("1re", PRIMARY, 10, 400, 8, 4, 2, 3), room("M1", NURSERY, 5, 100, 2))
LOW = school("Agitée", room("1re", PRIMARY, 10, 300, 45, 0, 0, 40), room("2e", PRIMARY, 0, 0, 0, missing=10))
PAPER, CLOSED, BROKEN = school("Papier", room("1re", PRIMARY, 0, 0, 0, missing=10)), school("En congé", open_days=0), SchoolCalls(uuid4(), "Cassée", UNREADABLE)


def figures(kind=PRIVATE, held=(CALM, LOW, PAPER, CLOSED, BROKEN)):
    rows = [{"id": s.id, "name": s.name, "modules": (FINANCE, PEDAGOGY)} for s in held] + [{"id": uuid4(), "name": "Caisse seule", "modules": (FINANCE,)}]
    asked = []

    class Portfolio:
        def schools(self, org, q=None): return rows
        def school(self, org, id): return next((r for r in rows if r["id"] == id), None)

    class Calls:
        def of(self, schools, month):
            asked.append(month); assert all(PEDAGOGY in s["modules"] for s in schools)
            return [next(h for h in held if h.id == s["id"]) for s in schools]
    given = {"policy": Policy.model(kind), "role": RESPONSIBLE, "organisation_name": "Groupe Espoir"}
    return AttendanceFigures(Portfolio(), Calls(), OrganisationActor(**{f.name: given.get(f.name, uuid4()) for f in fields(OrganisationActor)}), TODAY), rows, asked


def test_a_month_stops_today_and_never_starts_tomorrow():
    assert (Month.of(None, TODAY).first, Month.of(None, TODAY).last) == (date(2027, 1, 1), TODAY)
    assert Month.of("2026-12", TODAY).last == date(2026, 12, 31)
    with pytest.raises(RuleViolation):
        Month.of("2027-02", TODAY)
    assert months_since([START, date(2026, 11, 3)], TODAY) == ["2027-01", "2026-12", "2026-11", "2026-10", "2026-09"] and months_since([], TODAY) == ["2027-01"]


def test_the_rates_are_over_the_pupils_called_and_the_worst_comes_first():
    a = Attendance((CALM, LOW, PAPER))
    assert [(x.label, x.absence_rate, x.alarming) for x in a.by_school()] == [("Agitée", 15.0, True), ("Calme", 2.0, False)]
    assert (a.total.tally.called, a.total.absence_rate, a.total.expected, a.total.missing, a.total.unjustified) == (800, 6.9, 37, 12, 43)
    assert [(x.label, [d.label for d in x.detail]) for x in a.by_section()] == [("Maternelle", ["Calme"]), ("Primaire", ["Agitée", "Calme"])]
    assert [x.label for x in Attendance((LOW,)).by_class()] == ["1re", "2e"]                   # a class never called: last, not perfect


def test_few_pupils_never_make_an_alarm():
    assert not Attendance((school("Petite", room("1re", PRIMARY, 1, 10, 5)),)).total.alarming


def test_who_never_called_is_named_and_not_in_the_totals():
    d = figures()[0].whole(None)
    assert {m["name"]: m["why"] for m in d["missing"]} == {"Papier": "Aucun appel fait dans EduSync ce mois", "En congé": "Aucun jour de classe ce mois", "Cassée": "Appels illisibles pour le moment",
                                                           "Caisse seule": "Cette école n’a pas la partie Pédagogie d’EduSync"}
    assert d["total"]["missing_calls"] == 12 and d["schools"] == 6


def test_one_school_and_the_month_asked():
    read, rows, asked = figures()
    d = read.school(LOW.id, "2026-12")
    assert asked[0].code == "2026-12" and [c["absence_rate"] for c in d["classes"]] == [15.0, None] and d["missing"] is None
    assert read.school(PAPER.id, None)["missing"].startswith("Aucun appel")
    with pytest.raises(NotFound):
        read.school(uuid4(), None)
    with pytest.raises(RuleViolation):
        read.school(rows[-1]["id"], None)


def test_closed_to_an_organisation_that_does_not_follow_the_presences():
    read, _, asked = figures(COORDINATION)
    for ask in (lambda: read.whole(None), lambda: read.school(CALM.id, None)):
        with pytest.raises(RuleViolation):
            ask()
    assert asked == []


def test_the_paper_says_the_same():
    def words(d): return "\n".join(p.extract_text() for p in PdfReader(BytesIO(attendance_pdf(d))).pages)
    read = figures()[0]
    t = words(read.whole(None))
    assert all(w in t for w in ("Groupe Espoir", "janvier 2027", "20/01/2027", "15,0 %", "25 sur 37", "Non compté — Papier"))
    assert "Par classe" in words(read.school(LOW.id, None)) and "Aucun appel fait" in words(figures(held=(PAPER,))[0].whole(None))
