"""Reports, payment plans and takeover lines: what the rules need from the outside."""
from __future__ import annotations

from datetime import date
from typing import Any, Iterable, Mapping, Protocol
from uuid import UUID

from edusync.modules.finance_controls.domain.arrangements import CurrentEnrollment, PaymentPlan


class PupilScope(Protocol):
    """The pupils this person may see for one right (owner, 2026-11-17). Both raise OutOfScope."""

    def require_pupil(self, student_id: UUID) -> None: ...

    def require_charge(self, charge_id: UUID) -> None: ...


class ChangeTrail(Protocol):
    def change(self, action: str, entity_type: str, entity_id: Any, old: Mapping[str, Any] | None, new: Mapping[str, Any], reason: str | None = None) -> None: ...


class Deferrals(Protocol):
    def student_of(self, enrollment_id: UUID) -> UUID | None: ...

    def enrollment(self, enrollment_id: UUID) -> CurrentEnrollment | None: ...

    def current_enrollment(self, student_id: UUID) -> CurrentEnrollment | None: ...

    def registration_due(self, enrollment_id: UUID) -> dict[str, Any]: ...

    def of_enrollment(self, enrollment_id: UUID) -> list[dict[str, Any]]: ...

    def is_deferred(self, charge_id: UUID) -> bool: ...

    def close_expired(self, charge_id: UUID) -> None: ...

    def open(self, charge_id: UUID, until: date, reason: str) -> UUID | None:
        """None when another request opened one at the same moment."""

    def open_charge(self, deferral_id: UUID) -> UUID | None:
        """The fee of a report still open."""

    def end(self, deferral_id: UUID, reason: str) -> bool:
        """False when it was already ended."""


class PaymentPlans(Protocol):
    def current_enrollment(self, student_id: UUID) -> CurrentEnrollment | None: ...

    def current(self, enrollment_id: UUID) -> dict[str, Any] | None: ...

    def charges(self, enrollment_id: UUID) -> Iterable[Mapping[str, Any]]: ...

    def passages(self, enrollment_ids: Iterable[UUID]) -> Mapping[str, list[dict[str, Any]]]: ...

    def monthly_dues(self, enrollment_ids: Iterable[UUID]) -> Mapping[tuple[str, str], Any]: ...

    def pupils_without_plan(self) -> list[dict[str, Any]]:
        """Of the active year, in this person's scope."""

    def open(self, enrollment_id: UUID, plan: PaymentPlan, reason: str) -> UUID | None: ...

    def pupil_of(self, plan_id: UUID) -> dict[str, Any] | None:
        """(enrollment_id, student_id) of a plan still open."""

    def end(self, plan_id: UUID, reason: str) -> bool: ...


class HistoryLines(Protocol):
    def line(self, line_id: UUID) -> dict[str, Any] | None: ...

    def is_cancelled(self, line_id: UUID) -> bool: ...

    def settlement(self, regularization_id: UUID) -> dict[str, Any] | None: ...

    def cancel(self, line: Mapping[str, Any], settlement: Mapping[str, Any], reason: str) -> UUID:
        """A negative counter-entry at the date of the line; the line stays visible."""
