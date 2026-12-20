"""Rules of « encaisser », without a database. Fictitious data only."""
from datetime import date, timedelta
from decimal import Decimal as D
from uuid import uuid4

import pytest

from edusync.modules.finance_checkout.application.collect_payment import CollectPayment, CollectPaymentHandler
from edusync.modules.finance_checkout.domain.models import DueCharge
from edusync.modules.finance_checkout.domain.payment import Payment, PaymentPolicy, RegistrationDue, RegistrationItem, payment_lines
from edusync.modules.finance_checkout.ports.repositories import PupilAccount, RecordedPayment

TODAY = date(2026, 12, 20)
OPEN = PaymentPolicy(frozenset({"CASH", "BANK"}), frozenset({"CASH"}), future_months=True, partial_payments=True, minimum_deposit=D("0"))
PUPIL = uuid4()


def fee(label, net, **kw):
    return DueCharge(uuid4(), label, "CDF", D(net), **kw)


def lines(charges, chosen, amount, *, registration=RegistrationDue(False), policy=OPEN, dates={}, **kw):
    return payment_lines(Payment(PUPIL, tuple(c.id for c in chosen), D(amount), "CDF", **kw), charges, dates, registration, policy, TODAY)


def test_the_same_fee_twice_never_lets_in_more_money_than_it_can_receive():
    tenue = fee("Tenue", 1000)
    with pytest.raises(ValueError, match="deux fois"):
        lines([tenue], [tenue, tenue], 2000)


def test_every_franc_lands_on_a_fee_and_a_surplus_is_refused():
    a, b = fee("Tenue", 1000), fee("Inscription", 500)
    assert sum(x.amount for x in lines([a, b], [a, b], 1200)) == 1200
    with pytest.raises(ValueError, match="surplus"):
        lines([a, b], [a, b], 1501)


def test_registration_comes_before_other_fees_unless_the_payment_settles_both():
    inscription, tenue = fee("Inscription", 500), fee("Tenue", 1000)
    due = RegistrationDue(True, items=(RegistrationItem(inscription.id, "INSCRIPTION", D(500)),))
    with pytest.raises(ValueError, match="inscription"):
        lines([inscription, tenue], [tenue], 1000, registration=due)
    assert len(lines([inscription, tenue], [inscription, tenue], 1500, registration=due)) == 2


def test_school_policy():
    tenue = fee("Tenue", 1000)
    with pytest.raises(ValueError, match="Mode de paiement invalide"):
        lines([tenue], [tenue], 1000, mode="TROC")
    with pytest.raises(ValueError, match="pas autorisé"):
        lines([tenue], [tenue], 1000, mode="BANK")
    closed = PaymentPolicy(OPEN.known_modes, OPEN.accepted_modes, future_months=False, partial_payments=True, minimum_deposit=D("300"))
    with pytest.raises(ValueError, match="mois futur"):
        lines([tenue], [tenue], 1000, policy=closed, dates={tenue.id: TODAY + timedelta(1)})
    with pytest.raises(ValueError, match="acompte minimum"):
        lines([tenue], [tenue], 299, policy=closed, dates={tenue.id: TODAY})


class Ledger:
    def __init__(self, charges):
        self.charges, self.saved, self.steps = charges, None, []

    def lock_key(self, key): self.steps.append("lock")
    def recorded(self, key): self.steps.append("recorded"); return self.saved
    def open_session(self): self.steps.append("session"); return uuid4()
    def account_for_update(self, enrollment_id): return PupilAccount(tuple(self.charges), {}, RegistrationDue(False))
    def policy(self): return OPEN

    def save(self, payment, lines, *, session_id, key):
        self.steps.append("save")
        self.saved = RecordedPayment(uuid4(), "REC-1", payment.amount, payment.currency, payment.enrollment_id)
        return self.saved.id, self.saved.receipt_number


def test_the_same_key_gives_the_same_receipt_and_never_a_second_payment():
    tenue = fee("Tenue", 1000)
    ledger = Ledger([tenue])
    command = CollectPayment(Payment(PUPIL, (tenue.id,), D(400), "CDF"), "k")
    first, again = (CollectPaymentHandler(ledger)(command) for _ in range(2))
    assert (first["replayed"], again["replayed"], again["receipt_number"]) == (False, True, "REC-1")
    assert ledger.steps == ["lock", "recorded", "session", "save", "lock", "recorded"]
    with pytest.raises(ValueError, match="Idempotency-Key"):
        CollectPaymentHandler(ledger)(CollectPayment(Payment(PUPIL, (tenue.id,), D(401), "CDF"), "k"))
