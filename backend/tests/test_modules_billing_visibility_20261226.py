"""Subscriptions, modules of a school and « Qui voit quoi », without a database."""
from datetime import date
from decimal import Decimal as D
from types import SimpleNamespace
from uuid import uuid4

import pytest

from edusync.modules.school_modules.application.service import GiveModules, SchoolModulesQueries, SwitchModuleHandler
from edusync.modules.school_modules.domain.catalog import FINANCE, FINANCE_BUNDLE, PEDAGOGY, V1_MODULES, ModuleRuleError
from edusync.modules.subscriptions.application.lifecycle import DeadlinesHandler
from edusync.modules.subscriptions.application.settlement import SettlePaymentHandler
from edusync.modules.visibility.application.access import PersonalAccess
from edusync.modules.visibility.application.commands import ChangePolicyHandler
from edusync.modules.visibility.application.queries import MyClassesQueries, StandingQueries
from edusync.modules.visibility.domain import policy as vp
from edusync.shared.application.errors import NotFound, Refused

ACTOR = SimpleNamespace(user_id=uuid4(), membership_id=uuid4(), school_id=uuid4(), source="WEB", correlation_id=uuid4(), idempotency_key="k", permissions=set())


# --- subscriptions ---------------------------------------------------------------------------------------------------
class Deadlines:
    def __init__(self, *running, turn=True): self.running, self.turn, self.moves = running, turn, []
    def take_turn(self): return self.turn
    def mark_overdue(self, today): return 2
    def expire_payments(self): return 1
    def running_subscriptions(self): return self.running
    def move(self, s, status, *, modules_status, keep_open, reason): self.moves.append((s["id"], status, modules_status))


def sub(status, end, grace=10): return {"id": uuid4(), "status": status, "current_period_end": end, "grace_days": grace}


def test_deadlines_open_the_grace_then_limit_and_leave_the_others():
    late, over, fine = sub("ACTIVE", date(2026, 12, 20)), sub("GRACE", date(2026, 12, 1)), sub("ACTIVE", date(2027, 1, 1))
    book = Deadlines(late, over, fine)
    out = DeadlinesHandler(book, blocking=True).run(date(2026, 12, 26))
    assert book.moves == [(late["id"], "GRACE", "ACTIVE"), (over["id"], "LIMITED", "SUSPENDED")]
    assert (out["subscriptions"], out["invoices"], out["payments_expired"], len(out["transitions"])) == (3, 2, 1, 2)


def test_only_one_process_does_the_pass():
    book = Deadlines(sub("ACTIVE", date(2020, 1, 1)), turn=False)
    assert DeadlinesHandler(book, True).run(date(2026, 12, 26))["skipped"] is True and book.moves == []


class Settlements:
    def __init__(self, amount="10", currency="USD", status="PENDING", subscription="LIMITED"):
        self.p = {"id": uuid4(), "invoice_id": uuid4(), "status": status, "amount": amount, "currency": currency}
        self.i = {"id": self.p["invoice_id"], "total": "10", "paid_total": "0", "currency": "USD", "status": "ISSUED", "subscription_id": uuid4(),
                  "period_start": date(2026, 12, 1), "period_end": date(2026, 12, 31)}
        self.s = {"id": self.i["subscription_id"], "status": subscription, "current_period_start": date(2026, 11, 1), "current_period_end": date(2026, 11, 30), "grace_days": 5}
        self.did = []
    def payment(self, i): return self.p
    def invoice(self, i): return self.i
    def confirm_payment(self, i): self.did.append("confirm")
    def save_invoice(self, i, *, paid_total, status): self.did.append((paid_total, status))
    def subscription(self, i): return self.s
    def extend(self, s, **k): self.did.append((k["start"], k["end"], k["modules_until"]))
    def record_activation(self, s, **k): self.did.append("activated")


def test_a_full_payment_reopens_the_subscription_and_a_partial_one_does_not():
    book = Settlements(); out = SettlePaymentHandler(book, True).settle(book.p["id"])
    assert out == {"replayed": False, "invoice_status": "PAID", "paid_total": D(10)}
    assert book.did == ["confirm", (D(10), "PAID"), (date(2026, 12, 1), date(2026, 12, 31), date(2027, 1, 5)), "activated"]
    book = Settlements(amount="4"); SettlePaymentHandler(book, True).settle(book.p["id"]); assert book.did == ["confirm", (D(4), "PARTIALLY_PAID")]
    book = Settlements(subscription="CANCELLED"); SettlePaymentHandler(book, True).settle(book.p["id"]); assert len(book.did) == 2


def test_a_payment_is_settled_once_and_never_beyond_the_invoice():
    book = Settlements(status="SUCCEEDED"); assert SettlePaymentHandler(book, True).settle(book.p["id"])["replayed"] and book.did == []
    for wrong in (Settlements(amount="11"), Settlements(amount="0"), Settlements(currency="CDF")):
        with pytest.raises(ValueError, match="incompatible"):
            SettlePaymentHandler(wrong, True).settle(wrong.p["id"])
        assert wrong.did == []


# --- modules of a school ---------------------------------------------------------------------------------------------
class Register:
    def __init__(self, *active, subscription=None, status="ACTIVE"):
        self.on, self.off, self.subscription, self.status, self.audit = set(active), [], subscription, status, []
    def append(self, record): self.audit.append(record)
    def school(self, i): return {"id": i, "status": self.status} if self.status else None
    def catalogue(self): return {c: {"label": c, "description": "", "status": "ACTIVE", "dependencies": []} for c in (*V1_MODULES, PEDAGOGY)}
    def active_codes(self, i): return set(self.on)
    def latest(self, i): return [{"module_code": c, "status": "ACTIVE", "source": "MANUAL", "starts_at": None, "ends_at": None, "reason": "r", "subscription_id": None} for c in self.on]
    def give(self, i, code, reason): new = code not in self.on; self.on.add(code); return int(new)
    def open(self, i, code, reason): self.on.add(code); return uuid4()
    def close(self, i, code, reason):
        if code not in self.on: return None
        self.on.discard(code); return {"id": uuid4(), "subscription_id": self.subscription}
    def record_not_taken(self, i, code, reason): self.off.append(code)


def test_a_new_school_receives_what_it_took():
    r = Register(); GiveModules(r).at_creation(uuid4(), finance=False, pedagogy=True)
    assert PEDAGOGY in r.on and not r.on & set(FINANCE_BUNDLE) and tuple(r.off) == FINANCE_BUNDLE
    assert GiveModules(r).v1(uuid4()) == len(FINANCE_BUNDLE)


def test_the_finance_leaves_and_comes_back_with_its_reports():
    r = Register(*V1_MODULES, PEDAGOGY); switch = SwitchModuleHandler(r, r, ACTOR)
    out = switch.switch(uuid4(), FINANCE, "École sans caisse", on=False)
    assert not r.on & set(FINANCE_BUNDLE) and out["active"] is False and not next(m for m in out["modules"] if m["code"] == FINANCE)["active"]
    switch.switch(uuid4(), FINANCE, "La caisse revient", on=True)
    assert set(FINANCE_BUNDLE) <= r.on and [a.action for a in r.audit] == ["SCHOOL_MODULE_WITHDRAWN", "SCHOOL_MODULE_ACTIVATED"]


def test_a_module_of_the_subscription_or_the_last_one_stays():
    r = Register(*V1_MODULES, PEDAGOGY, subscription=uuid4())
    with pytest.raises(ModuleRuleError, match="abonnement"):
        SwitchModuleHandler(r, r, ACTOR).switch(uuid4(), PEDAGOGY, "On arrête ici", on=False)
    with pytest.raises(ModuleRuleError, match="seul module"):
        SwitchModuleHandler(Register(*V1_MODULES), r, ACTOR).switch(uuid4(), FINANCE, "On arrête ici", on=False)
    with pytest.raises(NotFound):
        SchoolModulesQueries(Register(status=None)).school(uuid4())
    assert r.audit == []


# --- « Qui voit quoi » -----------------------------------------------------------------------------------------------
class Reads:
    def __init__(self, finance=True, levels=None, grants=(), holds=True): self.finance, self.levels, self.grants, self.holds, self.saved = finance, levels or {}, list(grants), holds, []
    def finance_active(self, s): return self.finance
    def enroller_grants(self, s, u, **k): return self.grants
    def chosen_levels(self, s): return self.levels
    def set_level(self, s, a, l, u): self.saved.append((a, l))
    def append(self, record): self.saved.append(record.old_data)
    def holds_one_of(self, *a): return self.holds
    def money_from_other_roles(self, *a): return []
    def aliases(self): return {}
    def classes_by_role(self, *a): return []
    def titular_classes(self, *a): return ["6A"]
    def taught_classes(self, *a): return ["5B"]
    def headcounts(self, s, ids): return [{"class_id": i, "active": 49} for i in ids]
    def names(self, s, ids): return [{"id": i, "label": i, "section_label": "Sec"} for i in ids]


def access(**k): r = Reads(**k); return PersonalAccess(r, r)


def test_without_finance_nobody_holds_money_and_the_secretariat_enrolls():
    s, u = uuid4(), uuid4(); rights = {"finance.cash.read", "students.read"}
    assert access(finance=False).narrow(s, u, rights) == frozenset({"students.read"})
    got, scopes = access(finance=False, grants=[("enrollments.create", "SCHOOL", None)]).narrow(s, u, rights, (("finance.cash.read", "SCHOOL", None),))
    assert got == {"students.read", "enrollments.create"} and scopes == (("enrollments.create", "SCHOOL", None),)
    assert access(finance=False).standing_classes(s, u, uuid4()) == {}


def test_a_public_below_full_loses_its_money_rights_and_the_others_change_nothing():
    s, u = uuid4(), uuid4(); rights = frozenset({"finance.recovery.read", "students.read"})
    assert access().narrow(s, u, rights) == rights
    levels = {"DIRECTEUR_ETUDES": 1}
    assert access(levels=levels, holds=False).narrow(s, u, rights) == rights
    assert "finance.recovery.read" not in access(levels=levels).narrow(s, u, rights)


def test_the_classes_followed_come_from_the_levels_opened():
    a = access(levels={"TITULAIRE": 2, "ENSEIGNANT": 0})
    assert a.standing_classes(uuid4(), uuid4(), uuid4()) == {"6A": 2}
    q = StandingQueries(a, a.reads, None)
    assert q.followed_classes(ACTOR) == [{"class_id": "6A", "label": "6A", "section_label": "Sec", "level": 2}]
    with pytest.raises(Refused) as e:
        q.of_class(ACTOR, class_id=uuid4(), column=None, cumulative=True, year_id=None, currency="CDF")
    assert e.value.status == 403 and MyClassesQueries(a.reads, a.reads).mine(ACTOR)[0]["active"] == 49


def test_the_policy_is_checked_then_kept_with_what_was_there_before():
    assert vp.wanted_levels(None, {"TITULAIRE": 1}) == {"TITULAIRE": 1}
    for template, levels in (("INCONNU", None), (None, None), (None, {"TITULAIRE": 99}), (None, {"AUTRE": 1})):
        with pytest.raises(Refused) as e:
            vp.wanted_levels(template, levels)
        assert e.value.status == 422
    r = Reads(levels={"TITULAIRE": 0}); ChangePolicyHandler(r, r, ACTOR).change({"TITULAIRE": 2}, template=None)
    assert r.saved == [("TITULAIRE", 2), {"TITULAIRE": 0}]
