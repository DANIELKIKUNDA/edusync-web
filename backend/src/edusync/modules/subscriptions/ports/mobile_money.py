from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime
from typing import Any, Protocol
from uuid import UUID

from edusync.modules.subscriptions.domain.mobile_money import Initiation, PaymentRequest


class MobileMoney(Protocol):
    """The payment company."""

    def ask(self, request: PaymentRequest) -> Initiation:
        """Raises PaymentProviderUnavailable."""


class MobilePaymentBook(Protocol):
    def invoice(self, invoice_id: UUID, school_id: UUID) -> Mapping[str, Any] | None:
        """The invoice of this school only. Locked."""

    def open_payment(self, payment_id: UUID, invoice_id: UUID, school_id: UUID, request: PaymentRequest, *, provider: str,
                     expires: datetime) -> None: ...

    def provider_unavailable(self, payment_id: UUID, message: str) -> None: ...
    def asked(self, payment_id: UUID, initiation: Initiation) -> None: ...
