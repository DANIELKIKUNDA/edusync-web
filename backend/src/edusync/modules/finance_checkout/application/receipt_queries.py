"""Queries on receipts: they read and never write (asking for a PDF does not prove that a paper came out)."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Sequence
from uuid import UUID

from edusync.modules.finance_checkout.domain.receipts import ReceiptNotFound
from edusync.modules.finance_checkout.ports.receipts import CashierDirectory, ReceiptReader
from edusync.shared.application.context import ActorContext


def own_receipts_only(actor: ActorContext) -> UUID | None:
    """The cashier whose receipts this person is limited to; None for whoever sees every cash desk."""
    return None if "finance.cash.other.read" in actor.permissions else actor.user_id


def signed(facts: dict[str, Any], cashiers: CashierDirectory) -> dict[str, Any]:
    """The receipt with the name of whoever received the money."""
    if facts.get("school_id") and (not facts.get("cashier") or not facts.get("cashier_membership_id")):
        found = cashiers.find(facts["actor_user_id"], facts["school_id"])
        if found:
            return {**facts, "cashier": found["full_name"], "cashier_civility": found["civility"]}
    return facts


@dataclass(slots=True)
class ReceiptDocuments:
    reader: ReceiptReader
    cashiers: CashierDirectory
    actor: ActorContext
    render: Callable[..., bytes]                       # school, receipts, fmt, copies → the paper

    def one(self, payment_id: UUID, fmt: str | None) -> tuple[str, bytes]:
        receipt = self._receipt(payment_id)
        return receipt["receipt_number"], self._pdf([receipt], fmt)

    def of_basket(self, basket_id: UUID, fmt: str | None) -> bytes:
        return self._pdf([self._receipt(UUID(line["payment_id"])) for line in self.basket(basket_id)["lines"]], fmt)

    def selection(self, payment_ids: Sequence[UUID], fmt: str | None, *, offline_copy: bool = False) -> bytes:
        limited_to = own_receipts_only(self.actor)
        receipts = []
        for payment_id in payment_ids:
            cashier_id = self.reader.cashier_of(payment_id)
            if cashier_id is None or limited_to not in (None, cashier_id):
                raise ReceiptNotFound("Reçu introuvable")
            receipts.append({**self._receipt(payment_id), "offline_copy": offline_copy})
        return self._pdf(receipts, fmt)

    def basket(self, basket_id: UUID) -> dict[str, Any]:
        basket = self.reader.basket(basket_id)
        if not basket:
            raise ReceiptNotFound("Panier introuvable")
        return basket

    def _receipt(self, payment_id: UUID) -> dict[str, Any]:
        facts = self.reader.facts(payment_id)
        if not facts:
            raise ReceiptNotFound("Reçu introuvable")
        copies = self.reader.copies(payment_id)
        if copies:
            self.actor.require("finance.receipts.reprint")
        return {**signed(facts, self.cashiers), "copy_no": copies + 1}

    def _pdf(self, receipts: list[dict[str, Any]], fmt: str | None) -> bytes:
        settings = self.reader.settings()
        return self.render(school=self.reader.letterhead(), receipts=receipts, fmt=fmt or settings["receipt_format"],
                           copies=settings.get("receipt_copies") or 1)
