"""Writes of the notification centre: devices, reading, announcements of the platform."""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any
from uuid import NAMESPACE_URL, UUID, uuid4, uuid5

from edusync.modules.audit.domain.audit import AuditRecord
from edusync.modules.audit.ports.repositories import AuditRepository
from edusync.modules.communications.domain.outbound import Message, Recipient
from edusync.modules.notifications_center.domain.campaigns import Audience, Campaign, EmptyAudience, Reader, Target
from edusync.modules.notifications_center.domain.inbox import Device, PushChannel
from edusync.modules.notifications_center.ports.notifications import AudienceDirectory, CampaignBook, DeviceBook, Post
from edusync.shared.application.context import ActorContext
from edusync.shared.application.errors import NotFound, Refused
from edusync.shared.application.idempotency import IdempotentExecutor


@dataclass(slots=True)
class DeviceHandler:
    devices: DeviceBook

    def subscribe(self, reader: Reader, membership_id: UUID | None, device: Device, channel: PushChannel) -> dict[str, str]:
        channel.check(device.provider)
        known = self.devices.seen_again(reader, device.token)
        if known:
            return {"id": str(known), "status": "already_subscribed"}
        return {"id": str(self.devices.add(reader, membership_id, device)), "status": "subscribed"}

    def revoke(self, reader: Reader, device_id: UUID) -> dict[str, Any]:
        if not self.devices.revoke(reader, device_id):
            raise NotFound("Abonnement introuvable")
        return {"id": str(device_id), "revoked": True}


@dataclass(slots=True)
class TestPushHandler:
    __test__ = False
    devices: DeviceBook
    post: Post

    def send(self, reader: Reader) -> dict[str, Any]:
        """To the caller's own devices of this school, through the normal outbox / worker path."""
        n = self.devices.count(reader)
        if not n:
            raise Refused("Activez d’abord les notifications sur cet appareil", 409)
        out = self.post.request(reader.school_id, Message("PUSH_TEST", ["PUSH"], "Cet appareil recevra les notifications de votre école.",
                                                          [Recipient("USER", reader.user_id, user_id=reader.user_id)], f"push-test:{uuid4()}", reader.user_id,
                                                          subject="Notifications EduSync activées", link_path="/"))
        return {"message_id": out["id"], "devices": n, "status": "QUEUED"}


@dataclass(slots=True)
class AudienceResolver:
    directory: AudienceDirectory

    def resolve(self, target: Target) -> Audience:
        target.check()
        if target.type in ("PLATFORM_ROLE", "SCHOOL_ROLE"):
            level, words = ("PLATFORM", "plateforme") if target.type == "PLATFORM_ROLE" else ("SCHOOL", "école")
            if not self.directory.role_exists(level, target.role_code):
                raise Refused(f"Rôle {words} actif introuvable", 422)
        if target.type == "SCHOOLS":
            target.check_schools(self.directory.active_schools(target.school_ids))
        return Audience(tuple(self.directory.readers(target)))

    def preview(self, target: Target) -> dict[str, Any]:
        """Nothing is created; the send recomputes the audience."""
        try:
            return {**self.resolve(target).figures, "message": None, "mass": target.mass}
        except EmptyAudience as empty:
            return {"deliveries": 0, "people": 0, "schools": 0, "message": str(empty)}


@dataclass(slots=True)
class Sent:
    status_code: int
    body: dict[str, Any]
    replayed: bool
    readers: list[Reader] = field(default_factory=list)        # their bells update at once


@dataclass(slots=True)
class SendCampaignHandler:
    audience: AudienceResolver
    book: CampaignBook
    post: Post
    audit: AuditRepository
    idempotent: IdempotentExecutor
    actor: ActorContext

    def send(self, campaign: Campaign, *, key: str, payload: Mapping[str, Any], now: datetime) -> Sent:
        campaign.check(now)
        told: list[Reader] = []
        phones: list[Reader] = []

        def action():
            audience = self.audience.resolve(campaign.target)      # decided now, not at the preview
            audience.check_confirmed(campaign.confirmed_recipients)
            self.book.record(campaign, audience, self.actor.user_id)
            self._trace(campaign, audience, key)
            phones.extend(self.book.with_devices(campaign.id))
            if phones:
                self._ring(campaign, phones)
            told.extend(audience.readers)
            figures = audience.figures
            return 201, {"id": str(campaign.id), "recipient_count": figures["deliveries"], "people_count": figures["people"], "target": campaign.target.type,
                         "severity": campaign.severity}

        result = self.idempotent.execute(scope_key="platform", idempotency_key=key, operation="PLATFORM_NOTIFICATION_CAMPAIGN", payload=payload, school_id=None,
                                         actor_user_id=str(self.actor.user_id), action=action)
        if phones and not result.replayed:
            result.body["push"] = {"status": "QUEUED", "recipients_with_devices": len(phones)}
        return Sent(result.status_code, result.body, result.replayed, [] if result.replayed else told)

    def _ring(self, campaign: Campaign, phones: list[Reader]) -> None:
        """One platform message, one recipient per (account, school): the worker only targets the devices of that school."""
        people = [Recipient("USER", uuid5(NAMESPACE_URL, f"{r.user_id}:{r.school_id}"), user_id=r.user_id, target_school_id=r.school_id) for r in phones]
        self.post.request(None, Message("PLATFORM", ["PUSH"], campaign.body[:240], people, f"campaign-push:{campaign.id}", self.actor.user_id,
                                        subject=campaign.title[:120], link_path=campaign.link_path))

    def _trace(self, campaign: Campaign, audience: Audience, key: str) -> None:
        figures = audience.figures
        self.audit.append(AuditRecord(
            action="PLATFORM_NOTIFICATION_CAMPAIGN_SENT", entity_type="PlatformSystemNotification", entity_id=campaign.id, actor_user_id=self.actor.user_id,
            school_id=None, source=self.actor.source, correlation_id=self.actor.correlation_id, idempotency_key=key,
            new_data={"target": campaign.target.as_json(), "severity": campaign.severity, "recipient_count": figures["deliveries"], "people_count": figures["people"],
                      "confirmed_recipients": campaign.confirmed_recipients, "title": campaign.title, "link_path": campaign.link_path,
                      "expires_at": campaign.expires_at.isoformat() if campaign.expires_at else None}))
