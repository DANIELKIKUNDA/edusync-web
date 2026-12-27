"""What each school still has to finish, its pupils in danger, and the month on one page. No database here."""
from dataclasses import fields
from datetime import date, timedelta
from io import BytesIO
from uuid import uuid4

import pytest
from pypdf import PdfReader

from edusync.adapters.documents.organisation_report import report_pdf
from edusync.adapters.documents.organisation_work import work_pdf
from edusync.modules.attendance.domain.school_days import DayOff, SchoolDays
from edusync.modules.organisations.application.report import ReportQueries
from edusync.modules.organisations.application.work import WorkQueries
from edusync.modules.organisations.domain.figures import NO_YEAR, READ, UNREADABLE
from edusync.modules.organisations.domain.members import RESPONSIBLE, OrganisationActor
from edusync.modules.organisations.domain.organisation import COORDINATION, PRIVATE
from edusync.modules.organisations.domain.policy import ATTENDANCE, HEADCOUNTS, RESULTS, SUBJECTS, Policy
from edusync.modules.organisations.domain.work import Period, PupilFacts, Room, SchoolWork, due_periods
from edusync.modules.school_modules.domain.catalog import FINANCE, PEDAGOGY

TODAY = date(2027, 1, 22)                                        # a Friday
DAYS = SchoolDays(date(2026, 9, 1), date(2027, 7, 2))
ALL = frozenset(SUBJECTS)
CLASSES = [TODAY - timedelta(days=n) for n in range(60, 0, -1) if DAYS.closed(TODAY - timedelta(days=n)) is None]
PRIMARY = Period("TRIMESTRIEL", "P2", "2e période", date(2027, 1, 5))
SECONDARY = Period("SEMESTRIEL", "EX1", "Examen du 1er semestre", date(2027, 1, 8))


def pupil(absences=0, failed=None, reason=None):
    missed = CLASSES[-absences:] if absences else []
    return PupilFacts(tuple((d, d in missed, False) for d in CLASSES), tuple((d, d, reason) for d in missed) if reason else (), failed)


def school(name="A", **more):
    given = dict(last_use=TODAY, pupils=40, with_phone=30, with_birth=40, rooms=(Room(True, True, "TRIMESTRIEL", frozenset({"P2"})), Room(True, False, "SEMESTRIEL", frozenset({"TOT_S1"}))), calls=10, days=DAYS, periods=(PRIMARY, SECONDARY))
    return SchoolWork(uuid4(), name, READ, **{**given, **more})


def tasks(s, sees=ALL): return {t.code: t for t in s.tasks(sees, TODAY)}


def test_what_is_left_is_counted_and_the_least_done_comes_first():
    found = school().tasks(ALL, TODAY)
    assert [(t.code, t.left) for t in found if t.left] == [("TITULARS", 1), ("PHONES", 10)] and found[0].code == "TITULARS"
    assert tasks(school(with_phone=399, pupils=400))["PHONES"].share == 99                       # never 100 % while one is missing


def test_a_list_is_asked_ten_days_after_the_end_never_before():
    assert due_periods([PRIMARY, SECONDARY], date(2027, 1, 14)) == [] and due_periods([PRIMARY, SECONDARY], date(2027, 1, 15)) == [PRIMARY]
    assert "PROCLAIMED" not in tasks(school(periods=())) and tasks(school())["PROCLAIMED"].label == "Résultats proclamés : 2e période et Examen du 1er semestre"


def test_the_total_of_the_term_answers_for_its_exam_and_another_calendar_does_not():
    assert SECONDARY.answered_by(frozenset({"TOT_S1"})) and SECONDARY.answered_by(frozenset({"EX1"})) and not SECONDARY.answered_by(frozenset({"P1", "TOT_T1"})) and not PRIMARY.answered_by(frozenset({"TG"}))
    assert (tasks(school(rooms=(Room(True, True, None),)))).get("PROCLAIMED") is None              # the maternelle has no list


def test_a_school_in_holidays_owes_no_call():
    off = SchoolDays(DAYS.year_start, DAYS.year_end, off=(DayOff("Congé", TODAY - timedelta(days=9), TODAY),))
    assert "CALLS" not in tasks(school(days=off, calls=0)) and tasks(school(calls=4))["CALLS"].left == 6


def test_danger_needs_both_signs_and_forgets_the_days_sent_home_for_fees():
    d = school(facts=(pupil(5, True), pupil(5, False), pupil(5), pupil(0, True), pupil(0, False), pupil(5, True, "FEES"))).danger(ALL, TODAY)
    assert (d.both, d.absent, d.failing, d.share) == (1, 2, 2, 2.5)
    assert school(facts=(pupil(5, True),)).danger(ALL - {RESULTS}, TODAY) is None and school().danger(ALL, TODAY) is None


def actor(kind, chosen=None):
    given = {"policy": Policy(kind, frozenset(chosen)) if chosen else Policy.model(kind), "role": RESPONSIBLE, "organisation_name": "Groupe Espoir"}
    return OrganisationActor(**{f.name: given.get(f.name, uuid4()) for f in fields(OrganisationActor)})


HELD = [school("Finie", with_phone=40, rooms=(Room(True, True, "TRIMESTRIEL", frozenset({"P2"})),), calls=5, facts=(pupil(5, True),)), school("En retard", with_phone=1, with_birth=2, calls=0, last_use=None),
        SchoolWork(uuid4(), "Neuve", NO_YEAR), SchoolWork(uuid4(), "Cassée", UNREADABLE)]


def queries(kind=PRIVATE, chosen=None):
    class Portfolio:
        def schools(self, org, q=None): return [{"id": s.id, "name": s.name, "modules": (FINANCE, PEDAGOGY)} for s in HELD]

    class Works:
        def of(self, schools, today): return HELD
    return WorkQueries(Portfolio(), Works(), actor(kind, chosen), TODAY)


def test_the_school_with_the_most_left_comes_first_and_the_unread_are_named():
    d = queries().whole()
    assert [(x["name"], x["to_finish"]) for x in d["by_school"]] == [("En retard", 4), ("Finie", 0)] and (d["up_to_date"], d["schools"]) == (1, 4)
    assert [m["name"] for m in d["missing"]] == ["Neuve", "Cassée"] and d["danger"]["both"] == 1


def test_a_coordination_reads_only_what_its_policy_opens():
    d = queries(COORDINATION).whole()
    assert {t["code"] for x in d["by_school"] for t in x["tasks"]} == {"PHONES", "BIRTHS", "LEVELS"} and d["danger"] is None
    assert {t["code"] for x in queries(PRIVATE, {HEADCOUNTS, ATTENDANCE}).whole()["by_school"] for t in x["tasks"]} >= {"CALLS", "TITULARS"}


def test_the_sheet_of_the_work():
    text = "".join(p.extract_text() for p in PdfReader(BytesIO(work_pdf(queries().whole()))).pages)
    assert all(x in text for x in ("Suivi des écoles", "En retard — dernière utilisation : jamais", "Élèves en danger", "Non compté", "1 sur 40"))


@pytest.mark.parametrize("kind", [PRIVATE, COORDINATION])
def test_the_month_on_one_page_shows_only_what_may_be_seen(kind):
    line = {"code": str(HELD[1].id), "label": "En retard", "classes": 2, "pupils": {"girls": 18, "boys": 22, "total": 40}, "dropouts": {"total": 1}, "dropout_rate": 2.4}
    calls = {"code": str(HELD[1].id), "label": "En retard", "absence_rate": 4.5, "calls": 8, "expected": 10}
    fees = {"code": "x", "label": "En retard", "fees": [{"currency": "USD", "late": "1250.50", "rate": 61.0}], "received": [{"currency": "USD", "month": "300.00"}]}

    class Whole:
        def __init__(self, d): self.d = d
        def whole(self, *_): return self.d

    class Bell:
        def mine(self, today): return {"open": [{"school": {"name": "En retard"}, "title": f"Alerte {i}", "body": "Un <mot>."} for i in range(10)]}
    read = ReportQueries(Whole({"total": {**line, "code": "", "label": "Total"}, "by_school": [line], "movements": True, "missing": [{"name": "Neuve", "why": "Aucune année scolaire en cours"}]}),
                         Whole({"total": {**calls, "code": ""}, "by_school": [calls]}), Whole({"by_school": [fees], "total": {**fees, "label": "Total"}}), queries(kind), Bell(), actor(kind), TODAY)
    pages = PdfReader(BytesIO(report_pdf(read.month()))).pages
    text = pages[0].extract_text()
    assert len(pages) == 1 and "janvier 2027" in text and "40 élèves à l’école : 18 filles et 22 garçons" in text and "Et 2 autres alertes" in text
    assert ("1 250,50" in text) is (kind == PRIVATE) and ("4,5 %" in text) is (kind == PRIVATE)
