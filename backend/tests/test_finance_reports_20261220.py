"""Financial reports, recovery and fee tracking as commands and queries: the rules, without a database (20/12/2026)."""
from datetime import date, datetime
from types import SimpleNamespace as N
from uuid import uuid4

import pytest

from edusync.modules.finance_fee_tracking.application.queries import FeeTrackingQueries
from edusync.modules.finance_recovery.application import digest_send
from edusync.modules.finance_recovery.application.digest import greeting_of
from edusync.modules.finance_recovery.application.digest_schedule import reports_to_send
from edusync.modules.finance_recovery.application.queries import RecoveryQueries
from edusync.modules.finance_recovery.domain.pilotage import by_fee_breakdown, week_start
from edusync.modules.finance_recovery.domain.refusals import NoSchoolYear, NotFound, OutOfScope
from edusync.modules.finance_recovery.domain.summaries import by_section, summary_title
from edusync.modules.finance_reports.application.periodic import IssueReport, IssueReportHandler, name_cashiers, report_history
from edusync.modules.finance_reports.application.templates import CreateTemplateHandler, TemplateQueries

DAY = date(2026, 12, 19)


# ------------------------------------------------------------------ templates
class Templates:
    def __init__(self):
        self.rows, self.asked = {}, None

    def enabled(self):
        return list(self.rows.values())

    def by_code(self, code):
        return self.rows.get(code)

    def add(self, code, label, description, scope_mode, sections):
        if code in self.rows:
            return None
        self.rows[code] = {"code": code, "label": label, "scope_mode": scope_mode, "sections": sections}
        return self.rows[code]

    def collections(self, start, end, currency, *, own_cash_only):
        self.asked = own_cash_only
        return [{"category": "Minerval", "amount": "10.50"}, {"category": "Bus", "amount": "4.50"}]


def test_a_template_code_is_taken_once_and_the_refusal_is_readable():
    templates = Templates()
    from edusync.modules.finance_reports.domain.models import SYSTEM_TEMPLATES
    sections = list(SYSTEM_TEMPLATES[0]["sections"])
    create = CreateTemplateHandler(templates)
    create("MIEN", "Mon modèle", None, "MY_CASH", sections)
    with pytest.raises(FileExistsError, match="porte déjà ce code"):
        create("MIEN", "Encore", None, "MY_CASH", sections)
    with pytest.raises(FileExistsError):
        create(SYSTEM_TEMPLATES[0]["code"], "Même code que le système", None, "MY_CASH", sections)
    with pytest.raises(ValueError):
        create("AUTRE", "Autre", None, "TOUT", sections)
    assert list(templates.rows) == ["MIEN"]


def test_consolidating_every_cash_desk_needs_the_control_right():
    templates = Templates()
    templates.rows = {"TOUT": {"code": "TOUT", "scope_mode": "ALL_CASHIERS"}, "MOI": {"code": "MOI", "scope_mode": "MY_CASH"}}
    read = TemplateQueries(templates).preview
    with pytest.raises(PermissionError):
        read("TOUT", DAY, DAY, "CDF", may_see_other_cash=False)
    assert templates.asked is None
    assert read("TOUT", DAY, DAY, "CDF", may_see_other_cash=True)["total"] == "15.00" and templates.asked is False
    read("MOI", DAY, DAY, "CDF", may_see_other_cash=True)
    assert templates.asked is True
    with pytest.raises(LookupError):
        read("RIEN", DAY, DAY, "CDF", may_see_other_cash=True)


# ------------------------------------------------------------------ the official numbered report
class Desk:
    """Rows, register, archive and audit in one."""

    def __init__(self):
        self.issued, self.files, self.trail, self.steps = {}, {}, [], []

    def report_rows(self, school_id, **_):
        return {"profile": "FULL"}

    def cash_ledger(self, school_id, **_):
        return {}

    def hold(self, key):
        self.steps.append("hold")

    def issued_for(self, key):
        self.steps.append("look")
        return self.issued.get(key)

    def register(self, request, report):
        label = f"RAP-{len(self.issued) + 1}"
        self.issued[request.request_key] = {"id": label, "label": label, "report_label": label, "profile_code": request.profile_code, "period_type": request.period_type,
                                            "start_date": request.start, "end_date": request.end, "generated_by": request.user_id, "document_generation_id": None, "object_key": None}
        return self.issued[request.request_key]

    def store(self, data, **_):
        self.files["cle"] = data
        return "gen-1"

    def read(self, key):
        return self.files[key]

    def attach(self, report_id, generation_id):
        row = next(r for r in self.issued.values() if r["id"] == report_id)
        row.update(document_generation_id=generation_id, object_key="cle")

    def record(self, *event):
        self.trail.append(event)


def issue(desk, key="k1", start=DAY, user=None):
    from edusync.modules.finance_reports.domain.periodic import REPORT_PROFILES
    handler = IssueReportHandler(desk, desk, desk, desk, lambda report, label: f"PDF {label}".encode())
    return handler(IssueReport(uuid4(), user or USER, key, next(iter(REPORT_PROFILES)), "CUSTOM", start, DAY))


USER = uuid4()


def test_the_same_request_gives_back_the_same_number_and_bytes(monkeypatch):
    monkeypatch.setattr("edusync.modules.finance_reports.application.periodic.periodic_title", lambda *_: "Rapport")
    desk = Desk()
    first, again = issue(desk), issue(desk)
    assert (first.label, first.data, first.replayed) == ("RAP-1", b"PDF RAP-1", False)
    assert (again.label, again.data, again.replayed) == ("RAP-1", b"PDF RAP-1", True)
    assert desk.steps == ["hold", "look"] * 2 and len(desk.trail) == 1      # looked up only once the request is alone
    for other in ({"start": date(2026, 12, 1)}, {"user": uuid4()}):
        with pytest.raises(ValueError, match="déjà utilisée"):
            issue(desk, **other)
    desk.issued["k1"]["object_key"] = None
    with pytest.raises(ValueError, match="incomplet"):
        issue(desk)
    assert len(desk.issued) == 1


def test_the_history_mixes_numbered_reports_and_archived_documents_latest_first():
    store = N(official=lambda: [{"report_label": "RAP-1", "generated_at": 2}],
              archived=lambda caps: [{"id": 7, "title": "Journal", "generated_at": 3, "document_code": "finance.cash.journal"}] if "x" in caps else [])
    assert [r["report_label"] for r in report_history(store, ["x"])] == ["Document", "RAP-1"]
    assert len(report_history(store, [])) == 1 and len(report_history(store, ["x"], limit=1)) == 1


def test_cashiers_are_named_and_an_unknown_one_is_said_unknown():
    rows = name_cashiers([{"cashier_id": 1}, {"cashier_id": 2}, {"cashier_id": None}], lambda ids: {"1": "Marie"}, "—")
    assert [r["cashier_name"] for r in rows] == ["Marie", "—", "—"]
    assert name_cashiers([], lambda ids: pytest.fail("nobody to name"), "—") == []


# ------------------------------------------------------------------ recovery
MINE, OTHER, SEC, PRIM = uuid4(), uuid4(), uuid4(), uuid4()


class Reads:
    def __init__(self, visible=None, year=True):
        self.visible, self.has_year = visible, year

    def year(self, *_):
        return {"id": uuid4(), "label": "2026-2027", "start_date": DAY} if self.has_year else None

    def scope_classes(self, *_):
        return self.visible

    def classes(self, *_):
        return [{"id": MINE, "section_id": SEC}, {"id": OTHER, "section_id": PRIM}]

    def register_identity(self, *_):
        return {"name": "École"}

    school_identity = register_identity

    def class_register(self, school_id, year_id, class_id, currency):
        return {"class_label": str(class_id), "columns": [], "students": []} if class_id in (MINE, OTHER) else None


def queries(**k):
    return RecoveryQueries(Reads(**k), uuid4(), ())


def test_a_section_leader_never_reads_another_class():
    q = queries(visible={MINE})
    with pytest.raises(OutOfScope):
        q.class_register(None, OTHER, "CDF")
    with pytest.raises(OutOfScope):
        q.followup(OTHER, None, "CDF", None, True)
    assert [r["class_label"] for r in q.class_registers(None, None, "CDF")[2]] == [str(MINE)]
    with pytest.raises(NotFound, match="Aucun registre"):
        q.class_registers(None, PRIM, "CDF")
    with pytest.raises(NotFound, match="Classe introuvable"):
        queries().class_register(None, uuid4(), "CDF")


def test_without_a_school_year_the_badge_stays_at_zero_and_the_rest_says_why():
    q = queries(year=False)
    assert q.unpaid_badge("USD", DAY) == {"currency": "USD", "not_in_order": 0, "remaining": "0"}
    with pytest.raises(NoSchoolYear, match="Année scolaire introuvable"):
        q.classes(None)


def test_sections_are_added_up_and_titles_say_whose_figures_they_are():
    row = {"section_id": SEC, "section_label": "Secondaire", "debtors": 2, "in_order": 1, "not_in_order": 1, "expected": 100, "cash_collected": 20, "outside_cash": None,
           "regularized_total": 25, "remaining": 75}
    (line,) = by_section([row, row])
    assert (line["debtors"], line["expected"], line["outside_cash"], line["recovery_rate"]) == (4, 200, 0, 25.0)
    assert by_section([{**row, "expected": 0}])[0]["recovery_rate"] == 0
    assert summary_title("school", whole_school=True) == "SYNTHÈSE GLOBALE DE L'ÉCOLE"
    assert summary_title("school", whole_school=False, period_order=2) == "SYNTHÈSE MENSUELLE DE VOTRE PÉRIMÈTRE"
    assert summary_title("section", whole_school=True, fee_type_id=uuid4()) == "SYNTHÈSE CIBLÉE DE LA SECTION"


def test_money_by_fee_is_sorted_and_empty_lines_are_dropped():
    out = by_fee_breakdown([{"currency": "CDF", "fee": f, "today": v, "week": None, "month": 0, "year": v} for f, v in (("Bus", 5), ("Minerval", 50), ("Rien", 0))])
    assert [x["fee"] for x in out["CDF"]["today"]] == ["Minerval", "Bus"] and out["CDF"]["week"] == [] and out["USD"]["year"] == []
    assert week_start(DAY) == date(2026, 12, 14)


# ------------------------------------------------------------------ the letter to the responsibles
def reader(*permissions, whole=True):
    return N(user_id=uuid4(), permissions=frozenset(permissions), scopes_for=lambda c: (("SCHOOL", None),) if whole else (("SECTION", "SEC"),))


def test_who_receives_the_letter():
    read, cash = digest_send.READ, "finance.cash.other.read"
    assert digest_send.receives(reader(read, cash), "WEEK") and not digest_send.receives(reader(read), "MONTH") and not digest_send.receives(reader(cash), "MONTH")
    prefet = reader(read, "finance.reports.periodic.generate", whole=False)
    assert digest_send.receives(prefet, "MONTH") and not digest_send.receives(prefet, "WEEK")


def test_a_person_without_address_is_named_and_a_letter_never_leaves_twice(monkeypatch):
    people = [reader(digest_send.READ, "finance.cash.other.read") for _ in range(3)]
    names = {str(people[0].user_id): ("a@example.test", "Aline"), str(people[1].user_id): (None, "Benoît"), str(people[2].user_id): ("c@example.test", "Chantal")}
    monkeypatch.setattr(digest_send, "digest_pdf", lambda **_: b"%PDF")
    monkeypatch.setattr(digest_send, "paragraphs", lambda d: [])
    monkeypatch.setattr(digest_send, "title", lambda d: "Votre mois")
    keys = []
    post = N(members=lambda: people, letterhead=dict, addresses=lambda ids: names,
             compose=lambda *_: N(digest=N(start=DAY), greeting="Bonjour", classes=[], signature="EduSync", file_name="rapport.pdf"),
             send=lambda person, **k: keys.append(k["key"]) or person is people[0])
    assert digest_send.SendDigestHandler(post)("MONTH", None, "CDF") == {"sent": ["Aline"], "already_sent": ["Chantal"], "without_email": ["Benoît"]}
    assert keys[0] == f"digest:MONTH:2026-12-19:{people[0].user_id}"


def test_the_automatic_pass_skips_what_already_left():
    saturday = datetime(2026, 11, 21, 20, 30)
    assert reports_to_send(N(desks_of=lambda d: (2, 1), already_sent=lambda k, s: False), saturday) == ["WEEK"]
    assert reports_to_send(N(desks_of=lambda d: (2, 1), already_sent=lambda k, s: True), saturday) == []


def test_the_reader_is_greeted_by_his_most_senior_role():
    role = lambda code: {"code": code, "kind": "SYSTEM", "label": code.title(), "civility": "M"}
    assert greeting_of([role("CAISSIER"), role("PROMOTEUR")]) == greeting_of([role("PROMOTEUR")]) != greeting_of([role("CAISSIER")])
    assert greeting_of([]).startswith("Bonjour")


# ------------------------------------------------------------------ fee tracking
def test_fee_tracking_without_a_year_is_an_empty_page_and_always_carries_the_scope():
    seen = {}
    source = N(year=lambda *_: None, scope_classes=lambda *_: {MINE}, last_totals=None, student_summary=lambda *a, class_ids: seen.update(c=class_ids) or {"ok": 1})
    q = FeeTrackingQueries(source, uuid4(), ())
    assert q.students(None, "CDF", None, None, None, None, None, q=None, limit=10, offset=0) == {"academic_year": None, "currency": "CDF", "items": [], "total": 0, "limit": 10, "offset": 0}
    assert q.student(uuid4(), "CDF") == {"ok": 1} and seen == {"c": {MINE}}
