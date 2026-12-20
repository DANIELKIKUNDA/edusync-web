"""What the cash desk needs from outside. Every port of one command works in the SAME transaction."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any, Iterable, Mapping, Protocol, Sequence
from uuid import UUID

from edusync.modules.finance_checkout.domain.family_basket import FamilyBasket
from edusync.modules.finance_checkout.domain.models import DueCharge
from edusync.modules.finance_checkout.domain.payment import Payment, PaymentLine, PaymentPolicy, RegistrationDue
from edusync.modules.finance_checkout.domain.tender import PayableCharge, RecordedTender, Tender


@dataclass(frozen=True, slots=True)
class RecordedPayment:
    id: UUID
    receipt_number: str
    amount: Decimal
    currency: str
    enrollment_id: UUID


@dataclass(frozen=True, slots=True)
class PupilAccount:
    charges: tuple[DueCharge, ...]
    due_dates: Mapping[UUID, date | None]
    registration: RegistrationDue


class PaymentLedger(Protocol):
    def lock_key(self, key: str) -> None: ...

    def recorded(self, key: str) -> RecordedPayment | None: ...

    def open_session(self) -> UUID:
        """The cashier's open session of today, held; refuses a missing session or a closed day."""

    def account_for_update(self, enrollment_id: UUID) -> PupilAccount:
        """The fees of the pupil, held until the end of the transaction."""

    def policy(self) -> PaymentPolicy: ...

    def save(self, payment: Payment, lines: Sequence[PaymentLine], *, session_id: UUID, key: str) -> tuple[UUID, str]:
        """Writes the payment and its lines; returns its id and receipt number."""


@dataclass(frozen=True, slots=True)
class RecordedBasket:
    id: UUID
    fingerprint: str


class FamilyBasketLedger(Protocol):
    def lock_key(self, key: str) -> None: ...

    def recorded(self, key: str) -> RecordedBasket | None: ...

    def pupils_of_family(self, family_id: UUID, enrollment_ids: Iterable[UUID]) -> set[UUID]:
        """Among these enrollments, those of the family."""

    def open_session(self) -> UUID: ...

    def save(self, basket: FamilyBasket, payment_ids: Sequence[UUID], *, session_id: UUID, key: str) -> UUID: ...

    def read(self, basket_id: UUID) -> Mapping[str, Any]:
        """The basket as the cashier sees it: children, receipts, amounts."""


class TenderLedger(Protocol):
    def lock_key(self, key: str) -> None:
        """Two touches on « Encaisser » with one key are served one after the other."""

    def recorded(self, *, payment_key: str, fund_key: str) -> RecordedTender | None: ...

    def payable_for_update(self, enrollment_id: UUID) -> Iterable[PayableCharge]:
        """The unpaid fees of the pupil, held until the end of the transaction."""


class PaymentDesk(Protocol):
    def collect(self, tender: Tender, amount: Decimal, key: str) -> Mapping[str, Any]: ...


class AdvanceFundDesk(Protocol):
    def receive(self, tender: Tender, amount: Decimal, key: str) -> Mapping[str, Any]: ...


class AuditTrail(Protocol):
    def record(self, action: str, entity_type: str, entity_id: Any, facts: Mapping[str, Any]) -> None: ...
