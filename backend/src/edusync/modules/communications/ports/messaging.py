"""What sending a message needs. Nothing here calls a provider: the worker sends after the commit."""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any, Protocol
from uuid import UUID

from edusync.modules.communications.domain.outbound import Attachment, Credit, Message, Recipient


class AudienceReader(Protocol):
    def sections_of(self, school_id: UUID, kind: str, ref: UUID) -> list[str]:
        """The sections the section / class / pupil belongs to."""

    def guardians(self, school_id: UUID, kind: str, ref: UUID | None) -> Sequence[Mapping[str, Any]]:
        """Primary guardian of each family of the active pupils of the active year, once each, with the sections of the children."""


class SmsWallet(Protocol):
    def credit(self, school_id: UUID) -> Credit: ...

    def apply(self, *, school_id: UUID | str, movement: str, quantity: int, key: str, actor: UUID | str | None = None, source_type: str | None = None,
              source_id: UUID | str | None = None, reference: str | None = None, reason: str | None = None, provider_message_id: str | None = None,
              direction: str | None = None, provider_cost: Any = None, provider_cost_currency: str | None = None, commercial_price: Any = None,
              commercial_currency: str | None = None) -> dict[str, Any]:
        """One movement (SMS_WALLET_MODEL.md): row lock, idempotency key, role checks, never a negative balance."""


class ParentLine(Protocol):
    """EduSync Parents, seen from here."""
    def reached(self, guardians: Sequence[UUID]) -> int:
        """How many of them entered it."""

    def write(self, guardians: Sequence[UUID], body: str, message_id: str) -> int:
        """The letter each of them reads there; the phone rings after the commit. The same message is written once."""


class MessageBox(Protocol):
    def already_asked(self, school_id: UUID | None, key: str) -> dict[str, Any] | None: ...
    def record(self, school_id: UUID | None, message: Message, sms_units: int) -> UUID: ...
    def attach(self, school_id: UUID, message_id: UUID, attachment: Attachment) -> None: ...

    def address_to(self, school_id: UUID | None, message_id: UUID, recipient: Recipient, secret: str | None) -> None:
        """The secret (single-use link) is stored encrypted, bound to this recipient."""

    def announce(self, school_id: UUID | None, message_id: UUID, channels: Sequence[str]) -> None:
        """COMMUNICATION_REQUESTED: the worker reads it after the commit, applies the NotificationPolicy and sends."""
