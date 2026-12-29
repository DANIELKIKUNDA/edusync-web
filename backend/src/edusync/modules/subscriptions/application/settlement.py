from __future__ import annotations

from dataclasses import dataclass
from typing import Any
from uuid import UUID

from edusync.modules.subscriptions.domain import billing
from edusync.modules.subscriptions.ports.billing import SettlementBook


@dataclass(slots=True)
class SettlePaymentHandler:
    """Exactly-once settlement. The payment and invoice are locked before any balance changes."""
    book: SettlementBook
    blocking: bool

    def settle(self, payment_id: UUID, *, actor_user_id: UUID | None = None, reason: str = "Paiement Mobile Money confirmé") -> dict[str, Any]:
        payment = self.book.payment(payment_id)
        if not payment:
            raise ValueError("Paiement introuvable")
        invoice = self.book.invoice(payment["invoice_id"])
        if payment["status"] == "SUCCEEDED":
            return {"replayed": True, "invoice_status": invoice["status"], "paid_total": invoice["paid_total"]}
        done = billing.settle(payment, invoice)
        self.book.confirm_payment(payment_id)
        self.book.save_invoice(invoice["id"], paid_total=done.paid_total, status=done.invoice_status)
        if done.complete and invoice["subscription_id"]:
            self._reopen(invoice, actor_user_id, reason)
        return {"replayed": False, "invoice_status": done.invoice_status, "paid_total": done.paid_total}

    def _reopen(self, invoice, actor_user_id: UUID | None, reason: str) -> None:
        subscription = self.book.subscription(invoice["subscription_id"])
        if not subscription or subscription["status"] == "CANCELLED":
            return
        period = billing.paid_period(subscription, invoice, blocking=self.blocking)
        self.book.extend(subscription, start=period.start, end=period.end, modules_until=period.modules_until, reason=reason)
        if subscription["status"] != "ACTIVE":
            self.book.record_activation(subscription, actor_user_id=actor_user_id, reason=reason)
