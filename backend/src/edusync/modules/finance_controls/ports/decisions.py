"""Financial decisions: what the commands need from the outside."""
from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any, Iterable, Mapping, Protocol
from uuid import UUID

from edusync.modules.finance_controls.domain.decisions import DecisionRule


class EnrollmentScope(Protocol):
    """The pupils this person may decide for. Both raise OutOfScope."""

    def require_enrollment(self, enrollment_id: UUID) -> None: ...

    def require_charge(self, charge_id: UUID) -> None: ...


class Decisions(Protocol):
    def one_at_a_time(self, subject: Any) -> None:
        """Until the end of the transaction, nobody else works on the same subject."""

    def year_start(self, enrollment_id: UUID) -> date | None:
        """First day of the school year of this enrollment, None when it is not in the school."""

    def owns_charge(self, enrollment_id: UUID, charge_id: str) -> bool: ...

    def record(self, enrollment_id: UUID, rule: DecisionRule) -> dict[str, Any]: ...

    def enrollment_of(self, decision_id: UUID) -> UUID | None:
        """Of a decision still active."""

    def close_credits(self, decision_id: UUID, reason: str) -> int:
        """Refused (ValueError) when a credit of this decision was already used."""

    def cancel(self, decision_id: UUID, reason: str) -> dict[str, Any] | None:
        """None when it was no longer active."""

    def recalculate(self, school_id: UUID, enrollment_id: UUID) -> list[dict[str, Any]]: ...


class GroupTargets(Protocol):
    def current_year(self) -> dict[str, Any] | None: ...

    def fee_labels(self, codes: Iterable[str]) -> dict[str, str]: ...

    def staff_children(self, year_id: UUID) -> list[dict[str, Any]]:
        """Validated enrollments of the children of the staff, in this person's scope."""

    def already_decided(self, enrollment_ids: Iterable[UUID], codes: Iterable[str]) -> set[tuple[str, str]]:
        """(enrollment, fee code) that already have an active decision."""


class Responsibilities(Protocol):
    def lock_charge(self, charge_id: UUID) -> Mapping[str, Any] | None: ...

    def remaining(self, charge_id: UUID) -> Decimal: ...

    def replace_planned(self, charge: Mapping[str, Any], settler: str, amount: Decimal, name: str | None, reference: str | None,
                        reason: str) -> tuple[dict[str, Any], dict[str, Any] | None]:
        """(new one, the one it replaces)."""

    def set_payer(self, enrollment_id: UUID, payer: str, label: str | None, start: date, until: date | None, notes: str | None) -> dict[str, Any] | None:
        """None when the enrollment is not in the school."""
