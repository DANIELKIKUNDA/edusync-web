"""In-app notifications as business objects (N1 certification 2026-10).

* Inboxes: a platform account reads its platform notifications (school_id NULL); a school member reads its own
  notifications of that school. Read/unread, mark all, history with filters and keyset pagination, expiry.
* Campaigns (platform.notifications.system.send): targeting one/many/all active schools, a school role, a
  school member, all platform accounts, a platform role, a platform account. One notification per recipient
  per campaign (unique index), idempotent, audited, internal links only.
* Push devices (Firebase Cloud Messaging): registration token encrypted at rest, one row per device, revocable one by
  one; a token re-registered by another account or school is revoked for the previous one (no cross-account push).
  Push messages go through the communications outbox / worker like every external message (never sent in a request).
"""
from __future__ import annotations

import base64
import json
from dataclasses import replace
from datetime import datetime, timezone
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field, field_validator

from edusync.adapters.postgres_notifications_center import (PostgresBell, PostgresCampaignHistory, PostgresDeviceBook, audience_resolver, campaign_queries,
                                                            device_handler, inbox_queries, push_channel, send_campaign, test_push)
from edusync.bootstrap.dependencies import get_services, require_platform_actor, require_recent_mfa, require_school_actor
from edusync.bootstrap.services import AppServices
from edusync.modules.notifications_center.domain.campaigns import AudienceChanged, Campaign, HistoryFilters, Reader, Target
from edusync.modules.notifications_center.domain.inbox import After, Device, InboxFilters
from edusync.shared.application.context import ActorContext
from edusync.shared.application.errors import NotFound
from edusync.shared.domain.concurrency import IdempotencyConflict, IdempotencyInProgress
from edusync.shared.infrastructure.realtime import inbox_events, publish_inbox_changed, school_events
from edusync.shared.messaging.public_config import public_push_config

router = APIRouter(tags=["Notifications"])
SEND_CAP = "platform.notifications.system.send"


class PushSubscriptionInput(BaseModel):
    provider: str = Field(pattern="^(MOCK|WEBPUSH|FCM)$")
    endpoint: str = Field(min_length=8, max_length=4096)       # FCM registration token (never logged, encrypted at rest)
    device_label: str | None = Field(default=None, max_length=120)
    device_id: UUID | None = None
    platform: str | None = Field(default=None, max_length=32)
    browser: str | None = Field(default=None, max_length=48)

    def device(self) -> Device:
        return Device(self.provider, self.endpoint, self.device_label, self.device_id, self.platform, self.browser)


def _me(actor: ActorContext) -> Reader:
    return Reader(actor.user_id, actor.school_id)


def _platform(actor: ActorContext) -> Reader:
    return Reader(actor.user_id, None)


# ------------------------------------------------------------------ platform inbox

@router.get("/platform/inbox")
def platform_inbox(status: str | None = None, severity: str | None = None, limit: int = 30, cursor_at: str | None = None, cursor_id: UUID | None = None,
                   actor: ActorContext = Depends(require_platform_actor), services: AppServices = Depends(get_services)):
    filters, after = InboxFilters.of(status, severity), After.of(cursor_at, cursor_id)
    with services.platform_db.platform_transaction() as c:
        return inbox_queries(c).page(_platform(actor), filters, after, limit)


@router.post("/platform/inbox/{notification_id}/read")
def platform_inbox_read(notification_id: UUID, actor: ActorContext = Depends(require_platform_actor), services: AppServices = Depends(get_services)):
    with services.platform_db.platform_transaction() as c:
        row = PostgresBell(c).read_one(actor.user_id, notification_id)
    if not row:
        raise NotFound("Notification introuvable")
    return row


@router.post("/platform/inbox/read-all")
def platform_inbox_read_all(actor: ActorContext = Depends(require_platform_actor), services: AppServices = Depends(get_services)):
    with services.platform_db.platform_transaction() as c:
        return {"marked_read": PostgresBell(c).read_all(_platform(actor))}


@router.get("/platform/inbox/push/config")
def platformpublic_push_config(actor: ActorContext = Depends(require_platform_actor), services: AppServices = Depends(get_services)):
    return public_push_config(services.settings)


@router.post("/platform/inbox/push-subscriptions", status_code=201)
def platform_push_subscribe(body: PushSubscriptionInput, actor: ActorContext = Depends(require_platform_actor), services: AppServices = Depends(get_services)):
    with services.platform_db.platform_transaction() as c:
        out = device_handler(c, services.settings).subscribe(_platform(actor), None, body.device(), push_channel(services.settings))
        PostgresDeviceBook(c).forget_elsewhere(body.endpoint, _platform(actor))
    return out


@router.get("/platform/inbox/push-subscriptions")
def platform_push_list(actor: ActorContext = Depends(require_platform_actor), services: AppServices = Depends(get_services)):
    with services.platform_db.platform_transaction() as c:
        return {"items": PostgresDeviceBook(c).of(_platform(actor))}


@router.post("/platform/inbox/push-subscriptions/{subscription_id}/revoke")
def platform_push_revoke(subscription_id: UUID, actor: ActorContext = Depends(require_platform_actor), services: AppServices = Depends(get_services)):
    with services.platform_db.platform_transaction() as c:
        return device_handler(c).revoke(_platform(actor), subscription_id)


# ------------------------------------------------------------------ school inbox

def _need(actor: ActorContext, cap: str):
    try:
        actor.require(cap)
    except PermissionError as exc:
        raise HTTPException(403, str(exc)) from exc


@router.get("/notifications/inbox")
def school_inbox(status: str | None = None, severity: str | None = None, limit: int = 30, cursor_at: str | None = None, cursor_id: UUID | None = None,
                 actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services)):
    _need(actor, "notifications.internal.read")
    filters, after = InboxFilters.of(status, severity), After.of(cursor_at, cursor_id)
    with services.tenant_db.tenant_transaction(school_id=actor.school_id, user_id=actor.user_id) as c:
        return inbox_queries(c).page(_me(actor), filters, after, limit)


@router.post("/notifications/inbox/read-all")
def school_inbox_read_all(actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services)):
    # Same ownership rule as the single-item endpoint: this only changes the signed-in user's read state.
    if not ({"notifications.internal.read", "notifications.internal.dismiss"} & set(actor.permissions)):
        _need(actor, "notifications.internal.read")
    with services.tenant_db.tenant_transaction(school_id=actor.school_id, user_id=actor.user_id) as c:
        return {"marked_read": PostgresBell(c).read_all(_me(actor))}


@router.get("/notifications/push/config")
def schoolpublic_push_config(actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services)):
    _need(actor, "notifications.internal.read")
    return public_push_config(services.settings)


@router.get("/notifications/push-subscriptions")
def school_push_list(actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services)):
    _need(actor, "notifications.internal.read")
    with services.tenant_db.tenant_transaction(school_id=actor.school_id, user_id=actor.user_id) as c:
        return {"items": PostgresDeviceBook(c).of(_me(actor))}


@router.post("/notifications/push-subscriptions", status_code=201)
def school_push_subscribe(body: PushSubscriptionInput, actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services)):
    _need(actor, "notifications.internal.read")
    with services.tenant_db.tenant_transaction(school_id=actor.school_id, user_id=actor.user_id) as c:
        out = device_handler(c, services.settings).subscribe(_me(actor), actor.membership_id, body.device(), push_channel(services.settings))
    with services.platform_db.platform_transaction() as pc:      # another account's registration is invisible to this one
        PostgresDeviceBook(pc).forget_elsewhere(body.endpoint, _me(actor))
    return out


@router.post("/notifications/push-test")
def school_push_test(actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services)):
    """Test notification to the caller's own devices of this school, through the normal outbox / worker path."""
    _need(actor, "notifications.internal.read")
    with services.tenant_db.tenant_transaction(school_id=actor.school_id, user_id=actor.user_id) as c:
        return test_push(c).send(_me(actor))


@router.post("/notifications/push-subscriptions/{subscription_id}/revoke")
def school_push_revoke(subscription_id: UUID, actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services)):
    with services.tenant_db.tenant_transaction(school_id=actor.school_id, user_id=actor.user_id) as c:
        return device_handler(c).revoke(_me(actor), subscription_id)


# ------------------------------------------------------------------ campaigns

class TargetInput(BaseModel):
    type: str = Field(pattern="^(ALL_ACTIVE_SCHOOLS|SCHOOLS|SCHOOL_ROLE|SCHOOL_USER|PLATFORM_ALL|PLATFORM_ROLE|PLATFORM_USER)$")
    school_ids: list[UUID] = Field(default_factory=list, max_length=500)
    role_code: str | None = Field(default=None, max_length=96)
    user_id: UUID | None = None


class CampaignInput(BaseModel):
    title: str = Field(min_length=2, max_length=180)
    body: str = Field(min_length=2, max_length=2000)
    severity: str = Field(default="INFO", pattern="^(INFO|WARNING|CRITICAL)$")
    target: TargetInput
    link_path: str | None = Field(default=None, max_length=200)
    expires_at: datetime | None = None
    # Audience confirmed by the sender after the server-side preview. The send recomputes the audience (the server's
    # current truth) and refuses to reach MORE deliveries than confirmed: the sender reconfirms the new figure.
    confirmed_recipients: int | None = Field(default=None, ge=0)

    @field_validator("title", "body")
    @classmethod
    def _not_blank(cls, v: str) -> str:
        # trimmed at the ends only (line breaks inside the message are kept); never truncated silently
        v = v.strip()
        if len(v) < 2:
            raise ValueError("Texte obligatoire (2 caractères minimum, hors espaces).")
        return v


class PreviewInput(BaseModel):
    target: TargetInput


def _target(t: TargetInput) -> Target:
    return Target(t.type, tuple(t.school_ids), t.role_code, t.user_id)


@router.post("/platform/notification-campaigns/preview")
def preview_campaign(body: PreviewInput, actor: ActorContext = Depends(require_platform_actor), services: AppServices = Depends(get_services)):
    """Server-side audience estimate (nothing is created): deliveries, distinct people, schools. The send recomputes it."""
    actor.require(SEND_CAP)
    target = _target(body.target)
    with services.platform_db.platform_transaction() as c:
        return audience_resolver(c).preview(target)


@router.post("/platform/notification-campaigns", status_code=201)
def create_campaign(body: CampaignInput, response: Response, idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
                    actor: ActorContext = Depends(require_platform_actor), services: AppServices = Depends(get_services)):
    actor.require(SEND_CAP)
    key = (idempotency_key or "").strip()
    if not key or len(key) > 180:
        raise HTTPException(400, "En-tête Idempotency-Key obligatoire pour cette mutation")
    t, now = body.target, datetime.now(timezone.utc)
    campaign = Campaign(body.title, body.body, body.severity, _target(t), body.link_path, body.expires_at, body.confirmed_recipients)
    campaign.check(now)
    if t.type == "ALL_ACTIVE_SCHOOLS":
        require_recent_mfa(services, actor)  # step-up: message to every school
    try:
        with services.platform_db.platform_transaction() as c:
            sent = send_campaign(c, replace(actor, correlation_id=uuid4(), idempotency_key=key)).send(campaign, key=key, payload=body.model_dump(mode="json"), now=now)
    except AudienceChanged as exc:
        raise HTTPException(409, {"code": "AUDIENCE_CHANGED", **exc.audience,
                                  "message": f"L’audience a changé : {exc.audience['deliveries']} destinataire(s) au lieu de {body.confirmed_recipients} confirmé(s). Vérifiez puis confirmez à nouveau."}) from exc
    except (IdempotencyConflict, IdempotencyInProgress) as exc:
        raise HTTPException(409, str(exc)) from exc
    response.status_code = sent.status_code
    response.headers["Idempotent-Replayed"] = "true" if sent.replayed else "false"
    notified = [(str(r.user_id), str(r.school_id) if r.school_id else None) for r in sent.readers]
    if notified:
        publish_inbox_changed(services.settings.redis_url, notified)  # real-time: bells update immediately
    return sent.body


def _after(cursor: str | None) -> After | None:
    if not cursor:
        return None
    try:
        at, cid = json.loads(base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4)))
        return After(datetime.fromisoformat(at), UUID(str(cid)))
    except Exception as exc:  # noqa: BLE001 — forged cursor
        raise HTTPException(422, "Curseur de pagination invalide") from exc


@router.get("/platform/notification-campaigns")
def list_campaigns(q: str | None = None, severity: str | None = None, target: str | None = None, status: str | None = None,
                   author: UUID | None = None, date_from: datetime | None = None, date_to: datetime | None = None,
                   cursor: str | None = None, limit: int = 25, offset: int = 0,
                   actor: ActorContext = Depends(require_platform_actor), services: AppServices = Depends(get_services)):
    """History, most recent first, keyset-paginated (created_at, id); search on title and author; filters."""
    actor.require(SEND_CAP)
    filters, after = HistoryFilters(q, severity, target, status, author, date_from, date_to), _after(cursor)
    with services.platform_db.platform_transaction() as c:
        out = campaign_queries(c).page(filters, after, limit, offset)
    last = out["items"][-1] if out["has_more"] and out["items"] else None
    out["next_cursor"] = base64.urlsafe_b64encode(json.dumps([last["created_at"].isoformat(), str(last["id"])]).encode()).decode().rstrip("=") if last else None
    return out


@router.get("/platform/notification-campaigns/authors")
def campaign_authors(actor: ActorContext = Depends(require_platform_actor), services: AppServices = Depends(get_services)):
    actor.require(SEND_CAP)
    with services.platform_db.platform_transaction() as c:
        return {"items": PostgresCampaignHistory(c).authors()}


@router.get("/platform/notification-campaigns/{campaign_id}")
def campaign_detail(campaign_id: UUID, actor: ActorContext = Depends(require_platform_actor), services: AppServices = Depends(get_services)):
    """Read-only detail: content, target described, author, dates, status, audience figures and read count.
    A sent notification is immutable."""
    actor.require(SEND_CAP)
    with services.platform_db.platform_transaction() as c:
        return campaign_queries(c).one(campaign_id)


# ------------------------------------------------------------------ real-time streams (SSE)

_SSE_HEADERS = {"Cache-Control": "no-store", "X-Accel-Buffering": "no", "Connection": "keep-alive"}


@router.get("/platform/inbox/stream")
async def platform_inbox_stream(request: Request, actor: ActorContext = Depends(require_platform_actor), services: AppServices = Depends(get_services)):
    """Server-Sent Events: "your inbox changed" signals for this platform account (no content)."""
    return StreamingResponse(inbox_events(services.settings.redis_url, actor.user_id, None, request.is_disconnected),
                             media_type="text/event-stream", headers=_SSE_HEADERS)


@router.get("/live/stream")
async def school_live_stream(request: Request, actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services)):
    """Server-Sent Events (2026-11-01): « domains changed in your school » signals for every member — no data at all; each
    screen re-reads through the normal API with the member's own rights (see shared/infrastructure/realtime.py)."""
    return StreamingResponse(school_events(services.settings.redis_url, actor.school_id, request.is_disconnected),
                             media_type="text/event-stream", headers=_SSE_HEADERS)


@router.get("/notifications/stream")
async def school_inbox_stream(request: Request, actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services)):
    _need(actor, "notifications.internal.read")
    return StreamingResponse(inbox_events(services.settings.redis_url, actor.user_id, actor.school_id, request.is_disconnected),
                             media_type="text/event-stream", headers=_SSE_HEADERS)
