"""Sending a message to families and members: audience, cost, credit reservation and the outbox request.
Everything runs INSIDE the caller's business transaction."""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from edusync.modules.communications.domain import outbound as rules
from edusync.modules.communications.domain.outbound import Message, Recipient, SenderReach
from edusync.modules.communications.ports.messaging import AudienceReader, MessageBox, ParentLine, SmsWallet


@dataclass(slots=True)
class AudienceQueries:
    reader: AudienceReader

    def resolve(self, school_id: UUID, kind: str, ref: UUID | None, reach: SenderReach) -> list[Recipient]:
        """One recipient per guardian: a parent with several children is counted once."""
        kind = rules.audience(kind, ref)
        if reach.sections is not None and ref is not None and kind != "SCHOOL":
            reach.check_target(self.reader.sections_of(school_id, kind, ref))
        rows = self.reader.guardians(school_id, kind, ref)
        reach.check_recipients(rows)
        return [Recipient("GUARDIAN", r["id"], r["full_name"], r["phone"], r["email"]) for r in rows]


@dataclass(slots=True)
class PreviewQueries:
    wallet: SmsWallet

    def preview(self, school_id: UUID, recipients: Sequence[Recipient], channels: Sequence[str], body: str) -> dict[str, Any]:
        return rules.preview(recipients, channels, body, self.wallet.credit(school_id))


@dataclass(slots=True)
class ParentReachQueries:
    line: ParentLine

    def count(self, recipients: Sequence[Recipient], channels: Sequence[str]) -> int:
        return self.line.reached(rules.families(recipients)) if "PUSH" in channels else 0


@dataclass(slots=True)
class ParentLetterHandler:
    line: ParentLine

    def write(self, recipients: Sequence[Recipient], channels: Sequence[str], body: str, message_id: str) -> int:
        if "PUSH" not in channels:
            return 0
        told = self.line.write(rules.families(recipients), body, message_id)
        rules.check_reached(channels, told)
        return told


@dataclass(slots=True)
class RequestMessageHandler:
    box: MessageBox
    wallet: SmsWallet

    def request(self, school_id: UUID | None, message: Message) -> dict[str, Any]:
        """Idempotent on (school, idempotency key): a replay returns the first message unchanged."""
        message = message.checked(school_id)
        first = self.box.already_asked(school_id, message.idempotency_key)
        if first:
            return {"id": str(first["id"]), "replayed": True, "sms_units_reserved": first["sms_segments_reserved"], "recipients": first["recipient_count"]}
        units = message.sms_cost
        message_id = self.box.record(school_id, message, units)
        for a in message.attachments:
            self.box.attach(school_id, message_id, a)
        for r in message.recipients:
            self.box.address_to(school_id, message_id, r, message.secrets.get(r.ref))
        if units:       # raises SMS_INSUFFICIENT_CREDIT: the whole request is then rolled back
            self.wallet.apply(school_id=school_id, movement="RESERVATION", quantity=units, key=f"reserve:{message_id}", actor=message.created_by,
                              source_type="communication_message", source_id=message_id)
        self.box.announce(school_id, message_id, message.channels)
        return {"id": str(message_id), "replayed": False, "sms_units_reserved": units, "recipients": len(message.recipients)}
