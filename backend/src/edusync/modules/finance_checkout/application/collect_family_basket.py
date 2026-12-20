"""Command « encaisser le panier famille »: one payment and one receipt per line, all or nothing, safe to send again."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Mapping

from edusync.modules.finance_checkout.application.collect_payment import CollectPayment
from edusync.modules.finance_checkout.domain.family_basket import FamilyBasket
from edusync.modules.finance_checkout.ports.repositories import FamilyBasketLedger


@dataclass(frozen=True, slots=True)
class CollectFamilyBasket:
    basket: FamilyBasket
    idempotency_key: str


@dataclass(slots=True)
class CollectFamilyBasketHandler:
    ledger: FamilyBasketLedger
    collect: Callable[[CollectPayment], Mapping[str, Any]]     # the command « encaisser », with every rule of the cash desk

    def __call__(self, command: CollectFamilyBasket) -> dict[str, Any]:
        basket, key = command.basket, command.idempotency_key
        self.ledger.lock_key(key)
        recorded = self.ledger.recorded(key)
        if recorded:
            if recorded.fingerprint != basket.fingerprint:
                raise ValueError("Idempotency-Key déjà utilisée pour un autre panier")
            return {**self.ledger.read(recorded.id), "replayed": True}
        basket.require_valid()
        basket.require_family(self.ledger.pupils_of_family(basket.family_id, basket.enrollment_ids))
        session_id = self.ledger.open_session()
        payment_ids = []
        for number, line in enumerate(basket.lines, start=1):
            payment = self.collect(CollectPayment(line, f"{key}#L{number}"))
            if payment.get("replayed"):
                raise ValueError("Ligne de panier déjà encaissée séparément : actualisez le panier")
            payment_ids.append(payment["id"])
        basket_id = self.ledger.save(basket, payment_ids, session_id=session_id, key=key)
        return {**self.ledger.read(basket_id), "replayed": False}
