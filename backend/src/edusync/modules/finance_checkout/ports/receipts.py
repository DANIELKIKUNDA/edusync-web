"""Receipts: what the screens read (ReceiptReader) and what the printing queue writes (PrintQueue) are two separate ports."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Protocol, Sequence
from uuid import UUID


@dataclass(frozen=True, slots=True)
class QueuedReceipt:
    status: str
    cashier_id: UUID


class ReceiptReader(Protocol):
    def cashier_of(self, payment_id: UUID) -> UUID | None: ...

    def facts(self, payment_id: UUID) -> dict[str, Any] | None:
        """Everything written on the receipt."""

    def copies(self, payment_id: UUID) -> int: ...

    def settings(self) -> Mapping[str, Any]: ...

    def letterhead(self) -> Mapping[str, Any]: ...

    def basket(self, basket_id: UUID) -> dict[str, Any] | None: ...

    def queue(self, *, cashier_id: UUID | None, status: str, words: Sequence[str], limit: int, offset: int) -> dict[str, Any]: ...


class CashierDirectory(Protocol):
    def find(self, user_id: UUID, school_id: UUID) -> Mapping[str, Any] | None:
        """full_name and civility of the cashier."""


class PrintQueue(Protocol):
    def for_update(self, payment_id: UUID) -> QueuedReceipt | None: ...

    def copies(self, payment_id: UUID) -> int: ...

    def record_copy(self, payment_id: UUID) -> int:
        """One more paper copy; returns its number (1 = original)."""

    def mark(self, payment_id: UUID, status: str, reason: str | None = None) -> None: ...

    def submit_previous_days(self, cashier_id: UUID | None) -> int: ...
