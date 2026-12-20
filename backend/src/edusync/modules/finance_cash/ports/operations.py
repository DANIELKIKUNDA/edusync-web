"""What the cash desk needs to record an expense, correct a payment and close the school's day."""
from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Any, Collection, Mapping, Protocol, Sequence
from uuid import UUID

from edusync.modules.finance_cash.domain.correction import Due
from edusync.modules.finance_cash.domain.expense import Expense


class ChangeTrail(Protocol):
    def change(self, action: str, entity_type: str, entity_id: Any, old: Mapping[str, Any] | None, new: Mapping[str, Any], reason: str | None = None) -> None: ...


class ExpenseLedger(Protocol):
    def fee_label(self, fee_type_id: UUID) -> str | None: ...

    def open_session(self) -> dict[str, Any] | None:
        """The cashier's open session, locked."""

    def require_school_day_open(self, day: date) -> None: ...

    def require_session_of_today(self, day: date) -> None: ...

    def save_expense(self, session_id: UUID, expense: Expense) -> UUID: ...


class CorrectionLedger(Protocol):
    def today(self) -> date: ...

    def require_school_day_open(self, day: date) -> None: ...

    def payment(self, payment_id: UUID) -> dict[str, Any] | None:
        """The payment with its session's cashier, status and day."""

    def already_corrected(self, payment_id: UUID) -> bool: ...

    def save_reversal(self, payment: Mapping[str, Any], kind: str, reason: str, authority: str, *, session_id: UUID | None, day: date) -> UUID: ...

    def release_charges(self, payment_id: UUID) -> int:
        """What the payment settled becomes payable again; how many fees."""

    def note_reversal(self, session_id: UUID, payment_id: UUID, kind: str) -> None: ...

    def pays_in_advance(self, payment_id: UUID) -> bool: ...

    def pupil_exists(self, enrollment_id: UUID) -> bool: ...

    def dues(self, enrollment_id: UUID, charge_ids: Collection[UUID]) -> list[Due]:
        """Oldest first."""

    def copy_payment(self, payment: Mapping[str, Any], enrollment_id: UUID, plan: Sequence[tuple[UUID, Decimal]]) -> tuple[UUID, str]:
        """Same session, same time, same amount, same cashier: (new payment, new receipt number)."""

    def save_reassignment(self, payment: Mapping[str, Any], new_payment_id: UUID, enrollment_id: UUID, reason: str, authority: str) -> None: ...


class SchoolDayReader(Protocol):
    def today(self) -> date: ...

    def day_of(self, moment: datetime) -> date: ...

    def day(self, day: date) -> dict[str, Any] | None: ...

    def operations(self, day: date) -> list[dict[str, Any]]: ...

    def by_fee(self, day: date) -> list[dict[str, Any]]: ...

    def session_counts(self, day: date) -> tuple[int, int]:
        """(open, total)."""

    def snapshots(self, day: date) -> list[dict[str, Any]]: ...


class SchoolDayLedger(Protocol):
    def lock(self, day: date) -> dict[str, Any]:
        """The day, created if needed; a second closure at the same moment waits here."""

    def close(self, day_id: UUID, totals: Sequence[Mapping[str, str]], sessions: int) -> None: ...

    def reopen(self, day_id: UUID, reason: str) -> None: ...


class SupervisionNotice(Protocol):
    def payment_reversed(self, reversal: Mapping[str, Any], reason: str) -> None: ...

    def day_closed(self, report: Mapping[str, Any]) -> None: ...
