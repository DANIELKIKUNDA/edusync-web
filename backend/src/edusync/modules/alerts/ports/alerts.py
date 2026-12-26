"""What the alerts need: the facts of the school, the people, their inbox, and the book of incidents."""
from __future__ import annotations

from collections.abc import Collection, Mapping, Sequence
from contextlib import AbstractContextManager
from datetime import datetime
from typing import Any, Protocol
from uuid import UUID

from edusync.modules.alerts.domain.alerts import Alert, Target
from edusync.modules.alerts.domain.supervision import Finding, SchoolFacts


class AlertBox(Protocol):
    def apart(self) -> AbstractContextManager:
        """What is done inside may fail without undoing the business operation around it."""

    def people(self, school_id: UUID, target: Target) -> list[UUID]:
        """Active members who hold one of the rights, within the scope."""

    def already_told(self, school_id: UUID, user_id: UUID, alert: Alert) -> bool:
        """The same alert, recently."""

    def write(self, school_id: UUID, user_id: UUID, alert: Alert) -> None:
        """In their in-app inbox."""

    def send(self, school_id: UUID, user_ids: Sequence[UUID], alert: Alert) -> None:
        """On their phone, and by e-mail when the alert asks for it; the bell rings after the commit."""


class BusinessFacts(Protocol):
    def receipts_of_session(self, school_id: UUID, session_id: UUID) -> int: ...
    def fees_of_session(self, school_id: UUID, session_id: UUID) -> Sequence[Mapping[str, Any]]: ...
    def pupils_three_months_late(self, school_id: UUID) -> int: ...
    def pupil(self, school_id: UUID, student_id: UUID) -> Mapping[str, Any] | None: ...


class IncidentBook(Protocol):
    def facts(self, school_id: UUID) -> SchoolFacts: ...
    def open_incidents(self, school_id: UUID) -> list[dict[str, Any]]:
        """Locked."""

    def open(self, school_id: UUID, finding: Finding, now: datetime) -> UUID: ...
    def refresh(self, incident_id: UUID, finding: Finding, now: datetime) -> None: ...
    def escalate(self, incident_id: UUID) -> None: ...
    def reminded(self, incident_id: UUID, now: datetime) -> None: ...
    def resolve(self, incident_ids: Collection[UUID], now: datetime) -> None: ...


class IncidentDesk(Protocol):
    """The incidents the reader may see."""
    def visible(self, *, state: str, domain: str | None, severity: str | None) -> list[dict[str, Any]]: ...
    def counts(self) -> dict[str, int]: ...
    def locked(self, incident_id: UUID) -> Mapping[str, Any] | None: ...
    def record(self, incident_id: UUID, action: str) -> None: ...
