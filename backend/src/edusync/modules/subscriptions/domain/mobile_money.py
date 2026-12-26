"""A school pays its EduSync invoice by Mobile Money. Pure rules: what may be paid, what is kept of the phone number."""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any
from uuid import UUID

from edusync.shared.domain.errors import RuleViolation

NOT_PAYABLE = frozenset({"DRAFT", "VOID", "REFUNDED", "PAID"})
PROVIDER_STATUSES = frozenset({"CREATED", "PENDING", "SUCCEEDED", "FAILED"})


class PaymentProviderUnavailable(RuleViolation):
    def __init__(self, message: str):
        super().__init__(message, 503)


@dataclass(frozen=True, slots=True)
class PaymentRequest:
    payment_reference: str
    phone: str
    amount: Decimal
    currency: str

    @property
    def masked_phone(self) -> str:
        """All that is ever written down of the number."""
        return self.phone[:4] + "•••••" + self.phone[-3:]


@dataclass(frozen=True, slots=True)
class Initiation:
    provider_reference: str
    status: str
    raw_sha256: str


def payable(invoice: Mapping[str, Any] | None) -> bool:
    return bool(invoice) and invoice["status"] not in NOT_PAYABLE


def request_for(invoice: Mapping[str, Any], *, payment_id: UUID, phone: str, amount: Decimal, today: date) -> PaymentRequest:
    remaining = Decimal(invoice["total"]) - Decimal(invoice["paid_total"])
    if amount > remaining:
        raise RuleViolation(f"Le montant dépasse le solde de {remaining} {invoice['currency']}")
    return PaymentRequest(f"MOB-{today:%Y%m%d}-{str(payment_id)[:8].upper()}", phone, amount, invoice["currency"])


def provider_status(value: str) -> str:
    """An unknown answer is never taken for a success."""
    status = value.upper()
    return status if status in PROVIDER_STATUSES else "PENDING"
