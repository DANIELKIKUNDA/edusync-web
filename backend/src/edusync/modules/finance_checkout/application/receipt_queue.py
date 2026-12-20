"""Commands on the printing queue: confirm, send, fail or put back a receipt; put away the receipts of previous days."""
from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from edusync.modules.finance_checkout.application.receipt_queries import own_receipts_only
from edusync.modules.finance_checkout.domain.receipts import FAILED, PRINTED, ReceiptNotFound, must_write
from edusync.modules.finance_checkout.ports.receipts import PrintQueue
from edusync.modules.finance_checkout.ports.repositories import AuditTrail
from edusync.shared.application.context import ActorContext


@dataclass(frozen=True, slots=True)
class ChangeReceiptStatus:
    payment_id: UUID
    status: str
    reason: str | None = None


@dataclass(slots=True)
class ReceiptQueueHandler:
    queue: PrintQueue
    audit: AuditTrail
    actor: ActorContext

    def change(self, command: ChangeReceiptStatus) -> dict[str, str]:
        receipt = self.queue.for_update(command.payment_id)
        if not receipt or own_receipts_only(self.actor) not in (None, receipt.cashier_id):
            raise ReceiptNotFound("Reçu introuvable dans la file")
        status = command.status
        if not must_write(receipt.status, status):
            return {"payment_id": str(command.payment_id), "status": receipt.status}
        if status == PRINTED:
            if self.queue.copies(command.payment_id):
                self.actor.require("finance.receipts.reprint")
            copy_no = self.queue.record_copy(command.payment_id)
            self.audit.record("FINANCE_RECEIPT_PRINTED" if copy_no == 1 else "FINANCE_RECEIPT_REPRINTED", "FinanceReceipt", command.payment_id,
                              {"copy_no": copy_no})
        self.queue.mark(command.payment_id, status, (command.reason or "Impression non confirmée").strip() if status == FAILED else None)
        return {"payment_id": str(command.payment_id), "status": status}

    def put_away_previous_days(self) -> int:
        """Owner, 2026-12-01: receipts printed through the browser never left « À imprimer ». They move to « Envoyés », never
        « Imprimés » (no copy is recorded; a missing ticket is still printed from « Envoyés »)."""
        moved = self.queue.submit_previous_days(own_receipts_only(self.actor))
        if moved:
            self.audit.record("FINANCE_RECEIPT_QUEUE_CLEARED", "FinanceReceiptQueue", self.actor.school_id, {"moved_to_submitted": moved})
        return moved
