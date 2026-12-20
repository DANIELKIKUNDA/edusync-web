"""Family basket: the rules and the command, without a database. Fictitious data only."""
from dataclasses import replace
from decimal import Decimal as D
from uuid import UUID, uuid4

import pytest

from edusync.modules.finance_checkout.application.collect_family_basket import CollectFamilyBasket, CollectFamilyBasketHandler
from edusync.modules.finance_checkout.domain.family_basket import FamilyBasket
from edusync.modules.finance_checkout.domain.payment import Payment
from edusync.modules.finance_checkout.ports.repositories import RecordedBasket


def basket(*lines, mode="CASH", reference=None):
    lines = lines or ((uuid4(), "50000", "CDF"), (uuid4(), "20", "USD"))
    return FamilyBasket(uuid4(), tuple(Payment(e, (uuid4(),), D(a), c, mode, reference) for e, a, c in lines), mode, reference)


class Ledger:
    def __init__(self, strangers=()):
        self.strangers, self.saved, self.written = set(strangers), None, []

    def lock_key(self, key): ...
    def recorded(self, key): return self.saved
    def pupils_of_family(self, family_id, enrollment_ids): return set(enrollment_ids) - self.strangers
    def open_session(self): return uuid4()
    def read(self, basket_id): return {"basket_id": str(basket_id)}

    def save(self, basket, payment_ids, *, session_id, key):
        self.written.append(payment_ids)
        self.saved = RecordedBasket(uuid4(), basket.fingerprint)
        return self.saved.id


def desk(ledger, replayed=False):
    calls = []

    def collect(command):
        calls.append(command)
        return {"id": uuid4(), "replayed": replayed}
    return CollectFamilyBasketHandler(ledger, collect), calls


def test_the_chosen_mode_reaches_every_payment_and_the_same_key_never_pays_twice():
    ledger, b = Ledger(), basket(mode="MOBILE_MONEY", reference="MM-1234")
    handler, calls = desk(ledger)
    first, again = handler(CollectFamilyBasket(b, "k")), handler(CollectFamilyBasket(b, "k"))
    assert [(c.payment.mode, c.payment.reference, c.idempotency_key) for c in calls] == [("MOBILE_MONEY", "MM-1234", "k#L1"), ("MOBILE_MONEY", "MM-1234", "k#L2")]
    assert first["basket_id"] == again["basket_id"] and (first["replayed"], again["replayed"]) == (False, True) and len(ledger.written) == 1
    with pytest.raises(ValueError, match="autre panier"):
        handler(CollectFamilyBasket(replace(b, mode="CASH", reference=None), "k"))


def test_the_fingerprint_of_baskets_already_recorded_never_changes():
    u = [UUID(int=n) for n in range(1, 5)]
    b = FamilyBasket(u[0], (Payment(u[1], (u[3], u[2]), D("50000.00"), "CDF"),))
    assert b.fingerprint == "001beb7d54d653b0e5f3704f2b0123b1cc26adecae00b84a14d5996ec970a54a"
    assert replace(b, mode="BANK", reference="B-1").fingerprint == "e1168ee742d4c304120aa8ecb993d68c3d8f4d0d9678710dcd0f85c748a3391c"


def test_refusals_leave_nothing_written():
    child = uuid4()
    cases = [(basket((child, "1", "CDF"), (child, "2", "CDF")), Ledger(), "Une seule ligne"),
             (FamilyBasket(uuid4(), ()), Ledger(), "1 à 20"),
             (basket(*[(uuid4(), "1", "CDF")] * 21), Ledger(), "1 à 20"),
             (basket((child, "1", "CDF")), Ledger({child}), "cette famille")]
    for b, ledger, message in cases:
        handler, calls = desk(ledger)
        with pytest.raises(ValueError, match=message):
            handler(CollectFamilyBasket(b, "k"))
        assert not calls and not ledger.written
    ledger = Ledger()
    with pytest.raises(ValueError, match="séparément"):
        desk(ledger, replayed=True)[0](CollectFamilyBasket(basket(), "k"))
    assert not ledger.written


def test_one_child_may_pay_in_both_currencies_and_totals_stay_apart():
    child = uuid4()
    b = basket((child, "100", "CDF"), (child, "5", "USD"), (uuid4(), "50", "CDF"))
    b.require_valid()
    assert b.totals() == {"CDF": D(150), "USD": D(5)}
