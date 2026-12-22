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

import json
import re
from dataclasses import replace
from datetime import datetime, timezone
from uuid import NAMESPACE_URL, UUID, uuid4, uuid5

from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response
from fastapi.responses import StreamingResponse
import base64

from pydantic import BaseModel, Field, field_validator

from edusync.modules.notifications_center.application import commands, queries
from edusync.shared.application.errors import NotFound, Refused
from edusync.modules.notifications_center.application.commands import AudienceChanged, INDIVIDUAL, _revoke_token_elsewhere, _subscribe
from edusync.adapters.postgres_notifications_center import PostgresNotificationsCenterDesk
from edusync.adapters.postgres_idempotency import PostgresIdempotencyRepository
from edusync.adapters.postgres_repositories import PostgresAuditRepository
from edusync.bootstrap.dependencies import get_services, require_platform_actor, require_recent_mfa, require_school_actor
from edusync.bootstrap.services import AppServices
from edusync.modules.audit.domain.audit import AuditRecord
from edusync.shared.application.context import ActorContext
from edusync.shared.application.idempotency import IdempotentExecutor
from edusync.shared.domain.concurrency import IdempotencyConflict, IdempotencyInProgress
from edusync.bootstrap.settings import is_protected_env
from edusync.modules.communications.application.messaging import Recipient, request_message
from edusync.shared.messaging.sealing import PUSH_TOKEN, cipher, token_hash
from edusync.shared.infrastructure.realtime import inbox_events, publish_inbox_changed, school_events

router = APIRouter(tags=["Notifications"])
LINK_RE = re.compile(r"^/[A-Za-z0-9/_?=&.-]*$")
SEND_CAP = "platform.notifications.system.send"


# ------------------------------------------------------------------ helpers



def _validate_filters(status, severity):
    if status not in (None, "", "all", "unread", "read"):
        raise HTTPException(422, "Filtre de statut invalide")
    if severity not in (None, "", "INFO", "WARNING", "CRITICAL"):
        raise HTTPException(422, "Filtre de gravité invalide")
    return (None if status in (None, "", "all") else status), (severity or None)




class PushSubscriptionInput(BaseModel):
    provider: str = Field(pattern="^(MOCK|WEBPUSH|FCM)$")
    endpoint: str = Field(min_length=8, max_length=4096)       # FCM registration token (never logged, encrypted at rest)
    device_label: str | None = Field(default=None, max_length=120)
    device_id: UUID | None = None
    platform: str | None = Field(default=None, max_length=32)
    browser: str | None = Field(default=None, max_length=48)








def _push_config(settings) -> dict:
    """Public configuration for the browser: Firebase web app config + VAPID public key (never the service account)."""
    kind = (settings.push_provider or "disabled").lower()
    try:
        web = json.loads(settings.fcm_web_config_json) if settings.fcm_web_config_json else None
    except json.JSONDecodeError:
        web = None
    public_keys = {"apiKey", "authDomain", "projectId", "storageBucket", "messagingSenderId", "appId", "measurementId"}
    return {"provider": "fcm" if kind == "fcm" else ("fake" if kind in {"fake", "mock"} and not is_protected_env(settings.env) else "disabled"),
            "web_config": {k: v for k, v in (web or {}).items() if k in public_keys} or None,
            "vapid_public_key": settings.fcm_vapid_public_key or None}


# ------------------------------------------------------------------ platform inbox

@router.get("/platform/inbox")
def platform_inbox(status: str | None = None, severity: str | None = None, limit: int = 30, cursor_at: str | None = None, cursor_id: UUID | None = None,
                   actor: ActorContext = Depends(require_platform_actor), services: AppServices = Depends(get_services)):
    try:
        st, sev = _validate_filters(status, severity)
        with services.platform_db.platform_transaction() as c:
            return queries.platform_inbox(c, actor=actor, cursor_at=cursor_at, cursor_id=cursor_id, limit=limit, sev=sev, st=st)
    except (NotFound, Refused) as e:
        raise HTTPException(404 if isinstance(e, NotFound) else e.status, str(e)) from e


@router.post("/platform/inbox/{notification_id}/read")
def platform_inbox_read(notification_id: UUID, actor: ActorContext = Depends(require_platform_actor), services: AppServices = Depends(get_services)):
    try:
        with services.platform_db.platform_transaction() as c:
            row = commands.platform_inbox_read(c, actor=actor, notification_id=notification_id)
        if not row:
            raise HTTPException(404, "Notification introuvable")
        return dict(row)
    except (NotFound, Refused) as e:
        raise HTTPException(404 if isinstance(e, NotFound) else e.status, str(e)) from e


@router.post("/platform/inbox/read-all")
def platform_inbox_read_all(actor: ActorContext = Depends(require_platform_actor), services: AppServices = Depends(get_services)):
    try:
        with services.platform_db.platform_transaction() as c:
            n = commands.platform_inbox_read_all(c, actor=actor)
        return {"marked_read": n}
    except (NotFound, Refused) as e:
        raise HTTPException(404 if isinstance(e, NotFound) else e.status, str(e)) from e


@router.get("/platform/inbox/push/config")
def platform_push_config(actor: ActorContext = Depends(require_platform_actor), services: AppServices = Depends(get_services)):
    return _push_config(services.settings)


@router.post("/platform/inbox/push-subscriptions", status_code=201)
def platform_push_subscribe(body: PushSubscriptionInput, actor: ActorContext = Depends(require_platform_actor), services: AppServices = Depends(get_services)):
    try:
        with services.platform_db.platform_transaction() as c:
            return commands.platform_push_subscribe(c, actor=actor, body=body, services=services)
    except (NotFound, Refused) as e:
        raise HTTPException(404 if isinstance(e, NotFound) else e.status, str(e)) from e


@router.get("/platform/inbox/push-subscriptions")
def platform_push_list(actor: ActorContext = Depends(require_platform_actor), services: AppServices = Depends(get_services)):
    try:
        with services.platform_db.platform_transaction() as c:
            rows = queries.platform_push_list(c, actor=actor)
        return {"items": [dict(r) for r in rows]}
    except (NotFound, Refused) as e:
        raise HTTPException(404 if isinstance(e, NotFound) else e.status, str(e)) from e


@router.post("/platform/inbox/push-subscriptions/{subscription_id}/revoke")
def platform_push_revoke(subscription_id: UUID, actor: ActorContext = Depends(require_platform_actor), services: AppServices = Depends(get_services)):
    try:
        with services.platform_db.platform_transaction() as c:
            n = commands.platform_push_revoke(c, actor=actor, subscription_id=subscription_id)
        if not n:
            raise HTTPException(404, "Abonnement introuvable")
        return {"id": str(subscription_id), "revoked": True}
    except (NotFound, Refused) as e:
        raise HTTPException(404 if isinstance(e, NotFound) else e.status, str(e)) from e


# ------------------------------------------------------------------ school inbox

def _need(actor: ActorContext, cap: str):
    try:
        actor.require(cap)
    except PermissionError as exc:
        raise HTTPException(403, str(exc)) from exc


@router.get("/notifications/inbox")
def school_inbox(status: str | None = None, severity: str | None = None, limit: int = 30, cursor_at: str | None = None, cursor_id: UUID | None = None,
                 actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services)):
    try:
        _need(actor, "notifications.internal.read")
        st, sev = _validate_filters(status, severity)
        with services.tenant_db.tenant_transaction(school_id=actor.school_id, user_id=actor.user_id) as c:
            return queries.school_inbox(c, actor=actor, cursor_at=cursor_at, cursor_id=cursor_id, limit=limit, sev=sev, st=st)
    except (NotFound, Refused) as e:
        raise HTTPException(404 if isinstance(e, NotFound) else e.status, str(e)) from e


@router.post("/notifications/inbox/read-all")
def school_inbox_read_all(actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services)):
    # Same ownership rule as the single-item endpoint: this only changes the signed-in user's read state.
    try:
        if not ({"notifications.internal.read", "notifications.internal.dismiss"} & set(actor.permissions)):
            _need(actor, "notifications.internal.read")
        with services.tenant_db.tenant_transaction(school_id=actor.school_id, user_id=actor.user_id) as c:
            n = commands.school_inbox_read_all(c, actor=actor)
        return {"marked_read": n}
    except (NotFound, Refused) as e:
        raise HTTPException(404 if isinstance(e, NotFound) else e.status, str(e)) from e


@router.get("/notifications/push/config")
def school_push_config(actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services)):
    _need(actor, "notifications.internal.read")
    return _push_config(services.settings)


@router.get("/notifications/push-subscriptions")
def school_push_list(actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services)):
    try:
        _need(actor, "notifications.internal.read")
        with services.tenant_db.tenant_transaction(school_id=actor.school_id, user_id=actor.user_id) as c:
            rows = queries.school_push_list(c, actor=actor)
        return {"items": [dict(r) for r in rows]}
    except (NotFound, Refused) as e:
        raise HTTPException(404 if isinstance(e, NotFound) else e.status, str(e)) from e


@router.post("/notifications/push-subscriptions", status_code=201)
def school_push_subscribe(body: PushSubscriptionInput, actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services)):
    _need(actor, "notifications.internal.read")
    with services.tenant_db.tenant_transaction(school_id=actor.school_id, user_id=actor.user_id) as c:
        out = _subscribe(c, actor.user_id, actor.school_id, body, services.settings, actor.membership_id)
    with services.platform_db.platform_transaction() as pc:
        _revoke_token_elsewhere(pc, token_hash(body.endpoint), actor.user_id, actor.school_id)
    return out


@router.post("/notifications/push-test")
def school_push_test(actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services)):
    """Test notification to the caller's own devices of this school, through the normal outbox / worker path."""
    try:
        _need(actor, "notifications.internal.read")
        with services.tenant_db.tenant_transaction(school_id=actor.school_id, user_id=actor.user_id) as c:
            n, out = commands.school_push_test(c, actor=actor)
        return {"message_id": out["id"], "devices": n, "status": "QUEUED"}
    except (NotFound, Refused) as e:
        raise HTTPException(404 if isinstance(e, NotFound) else e.status, str(e)) from e


@router.post("/notifications/push-subscriptions/{subscription_id}/revoke")
def school_push_revoke(subscription_id: UUID, actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services)):
    try:
        with services.tenant_db.tenant_transaction(school_id=actor.school_id, user_id=actor.user_id) as c:
            n = commands.school_push_revoke(c, actor=actor, subscription_id=subscription_id)
        if not n:
            raise HTTPException(404, "Abonnement introuvable")
        return {"id": str(subscription_id), "revoked": True}
    except (NotFound, Refused) as e:
        raise HTTPException(404 if isinstance(e, NotFound) else e.status, str(e)) from e


# ------------------------------------------------------------------ campaigns

class Target(BaseModel):
    type: str = Field(pattern="^(ALL_ACTIVE_SCHOOLS|SCHOOLS|SCHOOL_ROLE|SCHOOL_USER|PLATFORM_ALL|PLATFORM_ROLE|PLATFORM_USER)$")
    school_ids: list[UUID] = Field(default_factory=list, max_length=500)
    role_code: str | None = Field(default=None, max_length=96)
    user_id: UUID | None = None


class CampaignInput(BaseModel):
    title: str = Field(min_length=2, max_length=180)
    body: str = Field(min_length=2, max_length=2000)
    severity: str = Field(default="INFO", pattern="^(INFO|WARNING|CRITICAL)$")
    target: Target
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
    target: Target




def _check_target(t: Target) -> None:
    if t.type in ("SCHOOL_ROLE", "PLATFORM_ROLE") and not t.role_code:
        raise HTTPException(422, "Rôle cible obligatoire")
    if t.type == "PLATFORM_USER" and not t.user_id:
        raise HTTPException(422, "Compte cible obligatoire")








@router.post("/platform/notification-campaigns/preview")
def preview_campaign(body: PreviewInput, actor: ActorContext = Depends(require_platform_actor), services: AppServices = Depends(get_services)):
    """Server-side audience estimate (nothing is created): deliveries, distinct people, schools. The send recomputes it."""
    try:
        actor.require(SEND_CAP)
        _check_target(body.target)
        with services.platform_db.platform_transaction() as c:
            return commands.preview_campaign(c, body=body)
    except (NotFound, Refused) as e:
        raise HTTPException(404 if isinstance(e, NotFound) else e.status, str(e)) from e
    


@router.post("/platform/notification-campaigns", status_code=201)
def create_campaign(body: CampaignInput, response: Response, idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
                    actor: ActorContext = Depends(require_platform_actor), services: AppServices = Depends(get_services)):
    try:
        actor.require(SEND_CAP)
        key = (idempotency_key or "").strip()
        if not key or len(key) > 180:
            raise HTTPException(400, "En-tête Idempotency-Key obligatoire pour cette mutation")
        if body.link_path and (not LINK_RE.match(body.link_path) or body.link_path.startswith("//")):
            raise HTTPException(422, "Lien interne uniquement (chemin relatif commençant par /)")
        if body.expires_at and body.expires_at <= datetime.now(timezone.utc):
            raise HTTPException(422, "La date d’expiration doit être dans le futur")
        t = body.target
        _check_target(t)
        if t.type not in INDIVIDUAL and body.confirmed_recipients is None:
            raise HTTPException(422, "Aperçu obligatoire avant une diffusion : confirmez le nombre de destinataires.")
        if t.type == "ALL_ACTIVE_SCHOOLS":
            require_recent_mfa(services, actor)  # step-up: message to every school
        request_actor = replace(actor, correlation_id=uuid4(), idempotency_key=key)
        pushed: list[dict] = []
        notified: list[tuple[str, str | None]] = []
        try:
            with services.platform_db.platform_transaction() as c:
                result = commands.create_campaign(c, actor=actor, body=body, key=key, notified=notified, pushed=pushed, request_actor=request_actor, t=t)
        except AudienceChanged as exc:
            raise HTTPException(409, {"code": "AUDIENCE_CHANGED", **exc.audience,
                                      "message": f"L’audience a changé : {exc.audience['deliveries']} destinataire(s) au lieu de {body.confirmed_recipients} confirmé(s). Vérifiez puis confirmez à nouveau."}) from exc
        except (IdempotencyConflict, IdempotencyInProgress) as exc:
            raise HTTPException(409, str(exc)) from exc
        response.status_code = result.status_code
        response.headers["Idempotent-Replayed"] = "true" if result.replayed else "false"
        if notified and not result.replayed:
            publish_inbox_changed(services.settings.redis_url, notified)  # real-time: bells update immediately
        if pushed and not result.replayed:
            result.body["push"] = {"status": "QUEUED", "recipients_with_devices": len(pushed)}
        return result.body
    except (NotFound, Refused) as e:
        raise HTTPException(404 if isinstance(e, NotFound) else e.status, str(e)) from e


def _history_filters(q, severity, target, status, author, date_from, date_to) -> tuple[list[str], dict]:
    where, params = [], {}
    words = [w for w in re.split(r"[\s\-'’.,;:/]+", (q or "").strip()) if w][:5]
    for i, w in enumerate(words):   # title or author, accents and case ignored (trigram index on the title)
        where.append(f"(edusync_search_key(p.title) LIKE '%' || edusync_search_key(CAST(:w{i} AS text)) || '%'"
                     f" OR edusync_search_key(coalesce(u.full_name,'')) LIKE '%' || edusync_search_key(CAST(:w{i} AS text)) || '%')")
        params[f"w{i}"] = w
    if severity:
        where.append("p.severity=:sev"); params["sev"] = severity
    if target:
        where.append("p.target_scope=:scope"); params["scope"] = target
    if status == "ACTIVE":
        where.append("(p.expires_at IS NULL OR p.expires_at>now())")
    elif status == "EXPIRED":
        where.append("p.expires_at IS NOT NULL AND p.expires_at<=now()")
    if author:
        where.append("p.created_by=CAST(:author AS uuid)"); params["author"] = str(author)
    if date_from:
        where.append("p.created_at>=CAST(:df AS timestamptz)"); params["df"] = date_from
    if date_to:
        where.append("p.created_at<CAST(:dt AS timestamptz)"); params["dt"] = date_to
    return where, params


@router.get("/platform/notification-campaigns")
def list_campaigns(q: str | None = None, severity: str | None = None, target: str | None = None, status: str | None = None,
                   author: UUID | None = None, date_from: datetime | None = None, date_to: datetime | None = None,
                   cursor: str | None = None, limit: int = 25, offset: int = 0,
                   actor: ActorContext = Depends(require_platform_actor), services: AppServices = Depends(get_services)):
    """History, most recent first, keyset-paginated (created_at, id); search on title and author; filters."""
    try:
        actor.require(SEND_CAP)
        if (severity and severity not in ("INFO", "WARNING", "CRITICAL")) or (status and status not in ("ACTIVE", "EXPIRED")) \
                or (target and not re.fullmatch(r"[A-Z_]{3,24}", target)) or (q and len(q) > 80):
            raise HTTPException(422, "Filtre inconnu")
        limit = max(1, min(limit, 100))
        where, params = _history_filters(q, severity, target, status, author, date_from, date_to)
        key = None
        if cursor:
            try:
                at, cid = json.loads(base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4)))
                key = {"ca": datetime.fromisoformat(at), "cid": str(UUID(str(cid)))}
            except Exception as exc:  # noqa: BLE001 — forged cursor
                raise HTTPException(422, "Curseur de pagination invalide") from exc
        with services.platform_db.platform_transaction() as c:
            rows, total = queries.list_campaigns(c, key=key, limit=limit, offset=offset, params=params, where=where)
        more = len(rows) > limit
        items = [dict(r) for r in rows[:limit]]
        nxt = base64.urlsafe_b64encode(json.dumps([items[-1]["created_at"].isoformat(), str(items[-1]["id"])]).encode()).decode().rstrip("=") if more and items else None
        return {"items": items, "total": total, "has_more": more, "next_cursor": nxt, "limit": limit, "offset": offset}
    except (NotFound, Refused) as e:
        raise HTTPException(404 if isinstance(e, NotFound) else e.status, str(e)) from e


@router.get("/platform/notification-campaigns/authors")
def campaign_authors(actor: ActorContext = Depends(require_platform_actor), services: AppServices = Depends(get_services)):
    try:
        actor.require(SEND_CAP)
        with services.platform_db.platform_transaction() as c:
            rows = queries.campaign_authors(c)
        return {"items": [dict(r) for r in rows]}
    except (NotFound, Refused) as e:
        raise HTTPException(404 if isinstance(e, NotFound) else e.status, str(e)) from e


@router.get("/platform/notification-campaigns/{campaign_id}")
def campaign_detail(campaign_id: UUID, actor: ActorContext = Depends(require_platform_actor), services: AppServices = Depends(get_services)):
    """Read-only detail: content, target described (names of the targeted schools / role / account, never the full
    recipient list), author, dates, status, audience figures and read count. A sent notification is immutable."""
    try:
        actor.require(SEND_CAP)
        with services.platform_db.platform_transaction() as c:
            audit_id, described, row = queries.campaign_detail(c, campaign_id=campaign_id)
        return {**dict(row), "target": described, "audit_event_id": str(audit_id) if audit_id else None}
    except (NotFound, Refused) as e:
        raise HTTPException(404 if isinstance(e, NotFound) else e.status, str(e)) from e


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
