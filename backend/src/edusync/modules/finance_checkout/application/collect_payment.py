"""Command « encaisser »: the selected fees of one pupil, one receipt, safe to send again."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Any, Callable

from edusync.modules.finance_checkout.domain.payment import Payment, payment_lines
from edusync.modules.finance_checkout.ports.repositories import PaymentLedger


@dataclass(frozen=True, slots=True)
class CollectPayment:
    payment: Payment
    idempotency_key: str
    use_anticipation: bool = False


@dataclass(slots=True)
class CollectPaymentHandler:
    ledger: PaymentLedger
    today: Callable[[], date] = date.today

    def __call__(self, command: CollectPayment) -> dict[str, Any]:
        payment, key = command.payment, command.idempotency_key
        self.ledger.lock_key(key)
        recorded = self.ledger.recorded(key)
        if recorded:
            if (recorded.enrollment_id, recorded.amount, recorded.currency) != (payment.enrollment_id, payment.amount, payment.currency):
                raise ValueError("Idempotency-Key déjà utilisée pour un autre encaissement")
            return {"id": recorded.id, "receipt_number": recorded.receipt_number, "amount": recorded.amount, "currency": recorded.currency,
                    "replayed": True}
        if command.use_anticipation:
            # The former simplified plan is retired: a plan goes through collect_with_plan, a free advance is a separate fund.
            raise ValueError("Le paiement anticipé s'encaisse désormais selon un plan de paiement anticipé (mois courant puis mois ciblés du plan)")
        session_id = self.ledger.open_session()
        account = self.ledger.account_for_update(payment.enrollment_id)
        lines = payment_lines(payment, account.charges, account.due_dates, account.registration, self.ledger.policy(), self.today())
        payment_id, receipt = self.ledger.save(payment, lines, session_id=session_id, key=key)
        return {"id": str(payment_id), "receipt_number": receipt, "amount": str(payment.amount), "currency": payment.currency, "replayed": False,
                "allocations": [{"label": x.label, "amount": str(x.amount)} for x in lines], "advance": None}
