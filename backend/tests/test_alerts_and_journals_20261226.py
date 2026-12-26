"""Alerts between roles, Vigie, reminders to teachers, the assistant and the audit journals, without a database."""
from contextlib import nullcontext
from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace
from uuid import uuid4

import pytest

from edusync.modules.alerts.application.incidents import HandleIncident, IncidentQueries
from edusync.modules.alerts.application.school_alerts import SchoolAlerts
from edusync.modules.alerts.application.supervision import SupervisionHandler
from edusync.modules.alerts.domain import alerts as say
from edusync.modules.alerts.domain import supervision as vigie
from edusync.modules.audit.application.queries import JournalQueries
from edusync.modules.audit.domain.history import reach
from edusync.modules.audit.ports.journal import JournalFilter
from edusync.modules.pedagogy.application.assistant import AssistantHandler
from edusync.modules.pedagogy.application.class_change import follow
from edusync.modules.pedagogy.application.class_results import ClassSheetQueries, PeriodQueries
from edusync.modules.pedagogy.application.followup import RemindTeachersHandler
from edusync.modules.pedagogy.domain.assistant import ClassView, notice
from edusync.modules.pedagogy.domain.class_sheet import class_sheet
from edusync.modules.platform_audit.application.commands import ExportJournalHandler
from edusync.modules.platform_audit.application.queries import PlatformJournalQueries
from edusync.modules.platform_audit.domain import journal as pj
from edusync.shared.application.errors import NotFound, Refused

SCHOOL, CASHIER, MANAGER, OWNER = uuid4(), uuid4(), uuid4(), uuid4()
NOW = datetime(2026, 12, 26, 9, tzinfo=timezone.utc)


# --- alerts ------------------------------------------------------------------------------------------------------------
class Box:
    def __init__(self, *people, broken=False): self.members, self.broken, self.written, self.sent, self.targets = people, broken, [], [], []
    def apart(self): return nullcontext()
    def people(self, school, target): self.targets.append(target); return list(self.members)
    def already_told(self, school, user, alert): return any(u == user and a.title == alert.title and a.body == alert.body for u, a in self.written)
    def write(self, school, user, alert):
        if self.broken: raise RuntimeError("boîte pleine")
        self.written.append((user, alert))
    def send(self, school, users, alert): self.sent.append((list(users), alert))


class Facts:
    def receipts_of_session(self, *_): return 2
    def fees_of_session(self, *_): return [{"fee": "Minerval", "amount": 45000, "currency": "CDF"}]
    def pupils_three_months_late(self, *_): return 1
    def pupil(self, *_): return {"name": "KABILA Jean", "class_label": "6e A", "section": "PRI"}


def test_the_leaders_are_told_and_never_the_person_who_did_it():
    box = Box(CASHIER, MANAGER); alerts = SchoolAlerts(box, Facts())
    session = {"id": uuid4(), "cdf": {"receipts": 45000, "expenses": 0, "variance": -500}, "usd": {}}
    assert alerts.cash_session_closed(SCHOOL, session, cashier="Caisse 1", by=CASHIER) == 1
    (user, alert), = box.written
    assert user == MANAGER and alert.title == "Écart à la clôture de caisse" and alert.severity == "WARNING" and alert.email
    assert alert.body == "Caisse 1 a clôturé sa caisse : 45 000 FC encaissés · 2 reçus. Dont Minerval 45 000 FC. Écart au comptage : manque de 500 FC."
    assert alerts.cash_session_closed(SCHOOL, session, cashier="Caisse 1", by=CASHIER) == 0 and len(box.sent) == 1      # the same alert once


def test_an_alert_problem_never_blocks_the_operation():
    assert SchoolAlerts(Box(MANAGER, broken=True), Facts()).waiver_requested(SCHOOL, dossier_id=uuid4(), dossier_label="Famille", child_names=["A"], by=CASHIER) == 0


def test_a_section_leader_only_hears_of_their_section_and_a_return_is_no_departure():
    box = Box(MANAGER); alerts = SchoolAlerts(box, Facts())
    assert alerts.student_left(SCHOOL, uuid4(), event="ABANDON", reason="Départ", by=CASHIER) == 1
    assert box.targets[0].scope_type == "SECTION" and box.targets[0].scope_value == "PRI" and box.written[0][1].body == "Abandon : KABILA Jean (6e A). Motif : Départ"
    assert alerts.student_left(SCHOOL, uuid4(), event="REINTEGRATE", reason=None, by=CASHIER) == 0
    assert say.audience("FINANCE").scope_type is None


def test_the_day_and_the_cancelled_receipt():
    day = say.cash_day_closed({"day": "2026-12-24", "totals": [{"currency": "CDF", "entries": 1500, "net": 1000}, {"currency": "USD", "entries": 0, "net": 0}]},
                              school_id=SCHOOL, three_months_late=2, by=CASHIER)
    assert day.body == "Journée de caisse du 2026-12-24 clôturée : 1 500 FC encaissés (net 1 000 FC). 2 élèves ont au moins 3 mois de retard de paiement (voir Recouvrement)."
    back = say.payment_reversed(reversal_id=1, receipt=None, amount="12.50", currency="USD", kind="ANNULATION", reason="Erreur", actor_name="Paul", by=CASHIER)
    assert (back.title, back.body) == ("Reçu annulé", "Reçu — (12,50 USD) annulé par Paul. Motif : Erreur")


# --- Vigie ---------------------------------------------------------------------------------------------------------------
def facts(**kw):
    quiet = dict(late_classes=[], forgotten_sessions=[], without_charges=0, waiting_dossiers={"n": 0, "oldest": None}, unprinted_receipts={"n": 0, "failed": 0},
                 failed_messages={"n": 0, "attempts": 0}, sync_conflicts=0, reversals={"n": 0, "amount": 0})
    return vigie.SchoolFacts(**{**quiet, **kw})


class Book:
    def __init__(self, measured, *known): self.measured, self.known, self.log = measured, list(known), []
    def facts(self, school): return self.measured
    def open_incidents(self, school): return self.known
    def open(self, school, finding, now): self.log.append(("open", finding.rule)); return "new"
    def refresh(self, i, finding, now): self.log.append(("refresh", i))
    def escalate(self, i): self.log.append(("escalate", i))
    def reminded(self, i, now): self.log.append(("reminded", i))
    def resolve(self, ids, now): self.log += [("resolve", i) for i in ids]


def run(book, finance=True, *people):
    box = Box(*(people or (MANAGER,)))
    return SupervisionHandler(book, SimpleNamespace(finance_active=lambda s: finance), SchoolAlerts(box, Facts())).evaluate(SCHOOL, NOW), box


def test_vigie_opens_tells_and_closes_by_itself():
    dossiers = {"n": 4, "oldest": NOW - timedelta(days=8)}
    book = Book(facts(waiting_dossiers=dossiers), {"id": "old", "rule_code": "SYNC_CONFLICT_BACKLOG", "fingerprint": "school"})
    out, box = run(book)
    assert out == {"findings": 1, "opened": 1, "notified": 1, "resolved": 1}
    assert book.log == [("open", "STALE_ENROLLMENT_DOSSIERS"), ("reminded", "new"), ("resolve", "old")]
    assert box.written[0][1].severity == "CRITICAL" and box.targets[0].capabilities == ("students.read",) and box.targets[0].category == "SUPERVISION"


def test_a_school_without_the_finance_module_hears_nothing_of_money():
    measured = facts(without_charges=3, reversals={"n": 5, "amount": 10}, late_classes=[{"id": 1, "label": "6e A", "late": 4, "total": 6, "rate": 66.7, "section_code": "PRI"}])
    assert run(Book(measured))[0]["findings"] == 3 and run(Book(measured), False)[0]["findings"] == 0


def test_two_failures_are_ordinary_life():
    assert vigie.anomalies(facts(failed_messages={"n": 2, "attempts": 2}, sync_conflicts=2, reversals={"n": 2, "amount": 1}), NOW) == []


@pytest.mark.parametrize("status,opened,last,severity,remind,escalate", [
    ("NEW", 10, 5, "WARNING", False, False), ("NEW", 30, 25, "WARNING", True, False),
    ("NEW", 60, 13, "WARNING", True, True), ("NEW", 60, 13, "CRITICAL", True, False),
    ("IN_PROGRESS", 60, 13, "WARNING", False, False), ("IN_PROGRESS", 60, 25, "WARNING", True, False), ("NEW", 1, None, "WARNING", True, False)])
def test_an_incident_nobody_takes_escalates_after_two_days(status, opened, last, severity, remind, escalate):
    hours = lambda n: None if n is None else NOW - timedelta(hours=n)
    due = vigie.reminder({"response_status": status, "opened_at": hours(opened), "last_notified_at": hours(last)}, severity, NOW)
    assert (due.remind, due.escalate) == (remind, escalate)


def test_an_anomaly_still_there_is_not_closed_by_hand():
    class Desk:
        def __init__(self, found): self.found, self.done = found, []
        def locked(self, i): return self.found
        def record(self, i, action): self.done.append(action)
        def visible(self, **kw): return []
        def counts(self): return {}
    desk = Desk({"condition_status": "OPEN"}); act = HandleIncident(desk).act
    act(uuid4(), "acknowledge"); act(uuid4(), "start")
    with pytest.raises(Refused, match="existe encore"): act(uuid4(), "close")
    HandleIncident(resolved := Desk({"condition_status": "RESOLVED"})).act(uuid4(), "close")
    assert desk.done == ["acknowledge", "start"] and resolved.done == ["close"]
    with pytest.raises(NotFound): HandleIncident(Desk(None)).act(uuid4(), "start")
    with pytest.raises(Refused) as no: IncidentQueries(desk).list(SimpleNamespace(permissions=set()), state="active", domain=None, severity=None)
    assert no.value.status == 403


# --- teachers and assistant ------------------------------------------------------------------------------------------------
class Bell:
    def __init__(self): self.told, self.direction = [], []
    def tell(self, user, title, body, *, not_again_within_days):
        if (user, title, body) in self.told: return False
        self.told.append((user, title, body)); return True
    def tell_direction(self, section, title, body, *, right, key): self.direction.append((section, title, body, right)); return 1


MAXIMA = {"max_p1": 20, "max_p2": 20, "max_ex1": 40, "max_p3": 20, "max_p4": 20, "max_ex2": 40, "max_p5": 0, "max_p6": 0, "max_ex3": 0}


def test_teachers_are_reminded_once_of_what_they_still_owe():
    def cell(course, pupils, graded, **kw): return {**MAXIMA, "membership_id": "m1", "user_id": "u1", "class_id": "c1", "class_label": "1re A", "course_code": course,
                                                    "course_label": course.title(), "has_exam": True, "pupils": pupils, "graded": graded, **kw}
    reader = SimpleNamespace(active_year=lambda: "y", cells=lambda *a: [cell("MATHS", 30, 28), cell("FRANCAIS", 30, 30), cell("CHANT", 30, 0, max_p1=0), cell("DESSIN", 0, 0)],
                             periods_ending=lambda y, a, b: [{"structure": "SEMESTRIEL", "code": "P1", "ends_on": b}])
    bell = Bell(); handler = RemindTeachersHandler(reader, bell)
    assert handler.before_the_end(date(2026, 11, 1)) == 1 and handler.before_the_end(date(2026, 11, 1)) == 0
    assert bell.told == [("u1", "Cotes à compléter avant le 04/11", "Maths — 1re A (P1) : 2 élèves sans cote")]
    reader.active_year = lambda: None
    assert handler.before_the_end(date(2026, 11, 1)) == 0


CLASS = {"id": "c1", "label": "1re A", "section_code": "SEC", "section_label": "Secondaire", "titular_user": "tit", "structure": "SEMESTRIEL", "programme_id": "p"}
LINE = {"course_code": "FR", "label": "Français", "calculable": True, "has_exam": True, "domain": None, "subdomain": None, "sort_order": 1, **MAXIMA}
PUPILS = [{"id": i, "last_name": n, "middle_name": None, "first_name": "X", "gender": "M", "status": "ACTIVE"} for i, n in (("e1", "ABA"), ("e2", "BOLA"))]
P1_OVER = {"P1": {"state": "CLOSED", "ends_on": date(2026, 10, 31)}}
mark = lambda pupil, value: {"student_id": pupil, "course_code": "FR", "period_code": "P1", "status": "NOTE", "value": value}


def told(grades, today, **kw):
    sheet = class_sheet({"id": "y"}, CLASS, [LINE], PUPILS, grades)
    return notice([ClassView(CLASS, "SEMESTRIEL", P1_OVER, sheet, **kw)], teachers={("c1", "FR"): "prof"}, proclaimed=set(), today=today)


def test_a_class_ready_is_told_to_its_titular_then_to_the_direction():
    ready = told([mark("e1", 12), mark("e2", 9)], date(2026, 11, 1))
    assert ready.messages() == [("tit", "Votre classe est prête à être proclamée", "1re A : proclamez les résultats de 1re période.")] and not ready.sections
    assert told([mark("e1", 12), mark("e2", 9)], date(2026, 11, 3)).sections == {("SEC", "Secondaire"): ["1re A — 1re période"]}


def test_a_missing_mark_goes_to_the_teacher_and_a_late_pupil_to_the_titular():
    assert told([mark("e1", 12)], date(2026, 11, 1)).messages() == [("prof", "Cotes de rattrapage à donner", "Français — 1re A (1re période) : 1 élève sans cote")]
    late = told([mark("e1", 12)], date(2026, 11, 1), arrivals={"e2": date(2026, 11, 20)}).messages()
    assert late == [("tit", "Élèves arrivés en retard : cotes à donner", "BOLA X (1re A) : 1 cote de rattrapage, vous pouvez les donner.")]


def test_the_assistant_reads_the_classes_and_rings_the_bells():
    classes = SimpleNamespace(class_=lambda c, y, m: CLASS, programme=lambda p: [LINE], pupils=lambda c, y: PUPILS, marks=lambda c, y: [mark("e1", 12), mark("e2", 9)],
                              arrivals=lambda c, y: {}, caught_up=lambda c, y: set())
    saved = [{"code": "P1", "starts_on": date(2026, 9, 7), "ends_on": date(2026, 10, 31), "sort_order": 1, "entry_closed_at": NOW}]
    periods = SimpleNamespace(periods=lambda y, s: (True, saved) if s == "SEMESTRIEL" else None)
    reader = SimpleNamespace(active_year=lambda: {"id": "y"}, classes=lambda y: [CLASS], teachers=lambda: {}, proclaimed=lambda y: set())
    bell = Bell()
    assert AssistantHandler(reader, ClassSheetQueries(classes), PeriodQueries(periods), bell).run(date(2026, 11, 10)) == 2
    assert bell.told[0][0] == "tit" and bell.direction == [("SEC", "Secondaire : résultats pas encore proclamés", "1re A — 1re période", "pedagogy.calendar.manage")]
    reader.proclaimed = lambda y: {("c1", "P1")}
    assert AssistantHandler(reader, ClassSheetQueries(classes), PeriodQueries(periods), Bell()).run(date(2026, 11, 10)) == 0


def test_marks_follow_the_pupil_to_the_new_class():
    class Marks:
        moved = []
        def maxima(self, c): return {"FR": {"P1": 40, "P2": 20}, "MA": {"P1": 20}}
        def taken(self, c): return {("MA", "P1")}
        def in_class(self, c): return [{"id": i, "course_code": k, "period_code": p, "status": s, "value": v, "max_value": 20} for i, k, p, s, v in
                                       ((1, "FR", "P1", "NOTE", 13), (2, "FR", "P2", "ABSENT", None), (3, "MA", "P1", "NOTE", 9), (4, "LATIN", "P1", "NOTE", 9))]
        def move(self, m, c): self.moved.append((m.mark["id"], m.value, m.maximum))
    assert follow(marks := Marks(), "old", "new") == 2 and marks.moved == [(1, 26, 40), (2, None, 20)]
    marks.maxima = lambda c: {}
    assert follow(marks, "old", "new") == 0


# --- journals ----------------------------------------------------------------------------------------------------------------
def test_the_history_of_a_record_needs_its_domain_and_its_scope():
    rights = {"students.read"}
    assert reach("Student", rights, []).whole_school and reach("Student", rights, [("SCHOOL", None), ("SECTION", "PRI")]).whole_school
    assert reach("Student", rights, [("SECTION", "pri")]).sections == ("PRI",)
    assert reach("Student", {"audit.entity.history.read"}, []) is None and reach("UserSecurity", rights, []) is None
    assert reach("FinancePayment", {"finance.receipts.read"}, [("SECTION", "PRI")]) is None                      # the school's money is not section data
    seen = []
    reader = SimpleNamespace(within=lambda s, r, e: False, history=lambda *a: seen.append(a) or ["x"])
    actor = SimpleNamespace(school_id=SCHOOL, permissions=rights, scopes_for=lambda c: [("SECTION", "PRI")])
    with pytest.raises(NotFound): JournalQueries(reader).entity_history(actor, "Student", uuid4())
    assert not seen
    reader.within = lambda s, r, e: True
    assert JournalQueries(reader).entity_history(actor, "Student", uuid4()) == ["x"]


def test_a_page_of_the_journal_tells_where_the_next_one_starts():
    rows = [{"id": i, "occurred_at": NOW - timedelta(minutes=i)} for i in range(5)]
    q = JournalQueries(SimpleNamespace(events=lambda s, w, after, limit: rows[:limit]))
    page = q.page(SCHOOL, JournalFilter(), limit=2, cursor_at=None, cursor_id=None)
    assert [r["id"] for r in page["items"]] == [0, 1] and page["has_more"] and page["next_cursor"]["id"] == 1
    assert q.page(SCHOOL, JournalFilter(), limit=5, cursor_at=None, cursor_id=None)["next_cursor"] is None
    with pytest.raises(Refused): q.page(SCHOOL, JournalFilter(), limit=2, cursor_at=NOW, cursor_id=None)


def test_the_platform_journal_masks_secrets_and_its_export_is_bounded_and_audited():
    event = {"correlation_id": "c", "idempotency_key": "k", "old_json": {"password": "x"}, "new_json": None}
    journal = SimpleNamespace(event=lambda i: event, same_correlation=lambda c, except_id: ["r"], still_exists=lambda e: {"school_exists": True}, export=lambda f, n: [("row",)] * 3)
    shown = PlatformJournalQueries(journal).event(uuid4())
    assert "idempotency_key" not in shown and shown["old_json"] == {"password": "[masqué]"} and shown["related"] == ["r"]
    audited, actor = [], SimpleNamespace(user_id=MANAGER, source="WEB", correlation_id=uuid4())
    handler = ExportJournalHandler(journal, SimpleNamespace(append=audited.append), actor)
    wanted = lambda start: pj.filters(None, None, None, None, None, start, None, None, None, None)
    recent = (datetime.now() - timedelta(days=3)).date().isoformat()
    assert len(handler.export(wanted(recent))) == 3 and audited[0].action == "PLATFORM_AUDIT_EXPORTED" and audited[0].new_data["rows"] == 3
    for start in (None, "2020-01-01"):
        with pytest.raises(Refused): handler.export(wanted(start))
    journal.export = lambda f, n: [("row",)] * n
    with pytest.raises(Refused, match="affinez"): handler.export(wanted(recent))
    assert len(audited) == 1
