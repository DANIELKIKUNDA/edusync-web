"""The books of the subscriptions (EduSync bills the school; never the school's own fees)."""
from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any, Mapping, Protocol, Sequence
from uuid import UUID

Row = Mapping[str, Any]


class DeadlineBook(Protocol):
    def take_turn(self) -> bool:
        """One process at a time: False when another one is already doing the pass."""

    def mark_overdue(self, today: date) -> int: ...

    def expire_payments(self) -> int:
        """Payment requests never confirmed in time."""

    def running_subscriptions(self) -> Sequence[Row]:
        """Locked for the pass."""

    def move(self, subscription: Row, status: str, *, modules_status: str, keep_open: bool, reason: str) -> None:
        """The subscription, its modules and its history, together. `keep_open`: the modules lose their closing date."""


class SettlementBook(Protocol):
    def payment(self, payment_id: UUID) -> Row | None:
        """Locked."""

    def invoice(self, invoice_id: UUID) -> Row:
        """Locked."""

    def confirm_payment(self, payment_id: UUID) -> None: ...

    def save_invoice(self, invoice_id: UUID, *, paid_total: Decimal, status: str) -> None: ...

    def subscription(self, subscription_id: UUID) -> Row | None:
        """Locked."""

    def extend(self, subscription: Row, *, start: date, end: date, modules_until: date | None, reason: str) -> None: ...

    def record_activation(self, subscription: Row, *, actor_user_id: UUID | None, reason: str) -> None: ...
