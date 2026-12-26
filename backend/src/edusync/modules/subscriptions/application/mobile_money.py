from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal
from uuid import UUID

from edusync.modules.subscriptions.domain import mobile_money as rules
from edusync.modules.subscriptions.domain.mobile_money import Initiation, PaymentProviderUnavailable, PaymentRequest
from edusync.modules.subscriptions.ports.mobile_money import MobileMoney, MobilePaymentBook
from edusync.shared.application.errors import NotFound


@dataclass(frozen=True, slots=True)
class StartMobilePayment:
    payment_id: UUID
    invoice_id: UUID
    school_id: UUID
    phone: str
    amount: Decimal


@dataclass(slots=True)
class StartMobilePaymentHandler:
    """Asks the phone to confirm. Success is never trusted here: only the signed message of the provider settles money."""
    book: MobilePaymentBook
    provider: MobileMoney
    provider_name: str
    lifetime: timedelta

    def start(self, command: StartMobilePayment, *, today: date, now: datetime) -> tuple[PaymentRequest, Initiation]:
        invoice = self.book.invoice(command.invoice_id, command.school_id)
        if not rules.payable(invoice):
            raise NotFound("Facture payable introuvable pour votre école")
        request = rules.request_for(invoice, payment_id=command.payment_id, phone=command.phone, amount=command.amount, today=today)
        self.book.open_payment(command.payment_id, command.invoice_id, command.school_id, request,
                               provider=self.provider_name, expires=now + self.lifetime)
        try:
            initiation = self.provider.ask(request)
        except PaymentProviderUnavailable as exc:
            self.book.provider_unavailable(command.payment_id, str(exc))
            raise
        self.book.asked(command.payment_id, initiation)
        return request, initiation
