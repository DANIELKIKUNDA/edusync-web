"""The enrollment tuition month may be collected before earlier monthly tuition, and only that month."""
from datetime import date, timedelta
from decimal import Decimal
from uuid import uuid4

import pytest

from edusync.adapters.postgres_finance_checkout import PostgresFinanceCheckoutRepository
from edusync.adapters.postgres_payment_ledger import registration_due
from edusync.modules.finance_checkout.domain.account import open_lines
from edusync.modules.finance_checkout.domain.models import DueCharge, validate_selection
from edusync.modules.finance_checkout.domain.payment import Payment, PaymentPolicy, require_policy


def _month(label, order):
    return DueCharge(uuid4(), label, "CDF", Decimal("55000"), periodicity="MONTHLY",
                     period_label=label, period_order=order, sequence_group="MONTHLY:SCOLARITE")


def test_enrollment_june_bypasses_predecessors_but_october_does_not():
    september, october, june = _month("Septembre", 1), _month("Octobre", 2), _month("Juin", 10)
    with pytest.raises(ValueError, match="Septembre"):
        validate_selection([september, october, june], [june.id])
    assert validate_selection([september, october, june], [june.id],
                              exempt_predecessors={june.id}) == Decimal("55000")
    with pytest.raises(ValueError, match="Septembre"):
        validate_selection([september, october, june], [october.id],
                           exempt_predecessors={june.id})


def test_exception_comes_only_from_ready_enrollment_bundle_with_configured_tuition_month():
    june, registration = uuid4(), uuid4()
    due = {"ready": True, "bundle": [{"fee_code": "SCOLARITE", "month": "06"},
                                      {"fee_code": "INSCRIPTION", "month": None}],
           "items": [{"charge_id": str(june), "fee_code": "SCOLARITE", "balance": "55000"},
                     {"charge_id": str(registration), "fee_code": "INSCRIPTION", "balance": "15000"}]}
    exceptions = lambda facts: registration_due(facts).month_exceptions
    assert exceptions(due) == {june}
    assert exceptions({**due, "ready": False}) == set()
    assert exceptions({**due, "bundle": [{"fee_code": "SCOLARITE", "month": None}]}) == set()
    assert exceptions({**due, "items": [{**due["items"][0], "balance": "0"}]}) == set()


def test_future_payment_policy_exempts_only_required_enrollment_month():
    policy = PaymentPolicy(frozenset({"CASH"}), frozenset({"CASH"}), future_months=False, partial_payments=True, minimum_deposit=Decimal("0"))
    june, october = _month("Juin", 10), _month("Octobre", 2)
    dates = {c.id: date.today() + timedelta(days=30) for c in (june, october)}
    require_policy(Payment(uuid4(), (june.id,), june.remaining, "CDF"), [june, october], dates, policy, date.today(), {june.id})
    with pytest.raises(ValueError, match="mois futur"):
        require_policy(Payment(uuid4(), (october.id,), october.remaining, "CDF"), [june, october], dates, policy, date.today(), {june.id})


def test_balance_unlocks_only_the_enrollment_month():
    september, october, june = _month("Septembre", 1), _month("Octobre", 2), _month("Juin", 10)
    balance = {row["id"]: row for row in open_lines([({"id": c.id}, c) for c in (september, october, june)], {june.id})}
    assert balance[june.id]["eligible"] is True
    assert balance[june.id]["requires"] == []
    assert balance[june.id]["lock_reason"] is None
    assert balance[october.id]["eligible"] is False
    assert balance[october.id]["requires"] == [str(september.id)]


def test_collect_accepts_configured_june_but_rejects_other_early_month(monkeypatch):
    from edusync.adapters.postgres_fee_schedules import PostgresFeeScheduleRepository
    from edusync.adapters.postgres_settings import PostgresSettingsRepository
    september, october, june = _month("Septembre", 1), _month("Octobre", 2), _month("Juin", 10)
    rows = [{"id": c.id, "due_date": date.today(), "label": c.label} for c in (september, october, june)]
    due = {"ready": True, "bundle": [{"fee_code": "SCOLARITE", "month": "06"}],
           "items": [{"charge_id": str(june.id), "fee_code": "SCOLARITE", "balance": "55000"}]}
    policy = {"accepted_modes": ["CASH"], "advance_payments_enabled": False,
              "future_charge_payments_enabled": False, "partial_min_amount": "0",
              "partial_payments_enabled": True}
    monkeypatch.setattr(PostgresFeeScheduleRepository, "registration_bundle_due", lambda *_: due)
    monkeypatch.setattr(PostgresSettingsRepository, "get_payment_policy", lambda *_: policy)

    class Result:
        def __init__(self, value=None, rows=None):
            self.value, self.rows = value, rows or []
        def mappings(self):
            return self
        def first(self):
            return self.value
        def all(self):
            return self.rows
        def scalar_one_or_none(self):
            return self.value

    class Connection:
        def __init__(self):
            self.writes = []
        def execute(self, statement, _params=None):
            sql = str(statement)
            if "FROM finance_payments" in sql and "idempotency_key" in sql:
                return Result()
            if "FROM finance_cash_sessions" in sql:
                return Result(value=uuid4())
            if "SELECT * FROM finance_charges" in sql:
                return Result(rows=rows)
            if sql.startswith(("INSERT", "UPDATE")):
                self.writes.append(sql)
                return Result()
            raise AssertionError(sql)

    conn = Connection()
    repo = PostgresFinanceCheckoutRepository(conn)
    monkeypatch.setattr(repo, "_lock_idempotency_key", lambda *_: None)
    monkeypatch.setattr(repo, "_require_day_open", lambda *_: None)
    monkeypatch.setattr(repo, "_cash_payable", lambda *_: [september, october, june])
    monkeypatch.setattr(repo, "next_receipt_number", lambda *_: "REC-JUNE")
    school, actor, membership, enrollment = (uuid4() for _ in range(4))
    result = repo.collect(school, actor, membership, enrollment, [june.id],
                          Decimal("55000"), "CDF", "june-test")
    assert result["receipt_number"] == "REC-JUNE"
    assert any("finance_payment_allocations" in sql for sql in conn.writes)
    before = len(conn.writes)
    with pytest.raises(ValueError, match="Septembre"):
        repo.collect(school, actor, membership, enrollment, [october.id],
                     Decimal("55000"), "CDF", "october-test")
    assert len(conn.writes) == before
