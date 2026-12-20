"""What the cash desk needs from outside. Every port of one command works in the SAME transaction."""
from __future__ import annotations

from decimal import Decimal
from typing import Any, Iterable, Mapping, Protocol
from uuid import UUID

from edusync.modules.finance_checkout.domain.tender import PayableCharge, RecordedTender, Tender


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
