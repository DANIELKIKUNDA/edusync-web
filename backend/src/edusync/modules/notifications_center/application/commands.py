"""Write side of notifications_center (lifted from the routes, architecture of 20/12/2026)."""
from __future__ import annotations

import json
from datetime import datetime
from uuid import NAMESPACE_URL, UUID, uuid4, uuid5
from edusync.adapters.postgres_notifications_center import PostgresNotificationsCenterDesk
from edusync.adapters.postgres_idempotency import PostgresIdempotencyRepository
from edusync.adapters.postgres_repositories import PostgresAuditRepository
from edusync.modules.audit.domain.audit import AuditRecord
from edusync.shared.application.idempotency import IdempotentExecutor
from edusync.bootstrap.settings import is_protected_env
from edusync.modules.communications.application.messaging import Recipient, request_message
from edusync.shared.messaging.sealing import PUSH_TOKEN, cipher, token_hash
from edusync.shared.application.errors import NotFound, Refused


MAX_RECIPIENTS = 50_000

def _inbox(c, user_id: UUID, school_id: UUID | None, status: str | None, severity: str | None, limit: int, cursor_at, cursor_id):
    limit = max(1, min(limit, 100))
    rows = PostgresNotificationsCenterDesk(c).select_notifications({"u": str(user_id), "s": str(school_id) if school_id else None, "st": status, "sev": severity,
         "ca": cursor_at, "cid": cursor_id, "lim": limit + 1})
    unread = PostgresNotificationsCenterDesk(c).count_notifications({"u": str(user_id), "s": str(school_id) if school_id else None})
    items = [dict(r) for r in rows[:limit]]
    last = items[-1] if len(rows) > limit and items else None
    return {"items": items, "unread": int(unread), "next_cursor": {"at": last["created_at"].isoformat(), "id": str(last["id"])} if last else None}

def _cursor(cursor_at: str | None, cursor_id: UUID | None):
    if (cursor_at is None) != (cursor_id is None):
        raise Refused("Curseur incomplet", 422)
    try:
        return datetime.fromisoformat(cursor_at) if cursor_at else None
    except ValueError as exc:
        raise Refused("Curseur invalide", 422) from exc

def _push_accepts(settings, provider: str) -> bool:
    configured = (settings.push_provider or "disabled").lower()
    if provider == "FCM":
        return configured == "fcm" or (configured in {"fake", "mock"} and not is_protected_env(settings.env))
    if provider == "MOCK":
        return not is_protected_env(settings.env)
    return False

def _subscribe(c, user_id: UUID, school_id: UUID | None, body, settings, membership_id: UUID | None = None) -> dict:
    if not _push_accepts(settings, body.provider):
        raise Refused("Ce fournisseur de notifications push n’est pas configuré sur ce serveur", 409)
    h = token_hash(body.endpoint)  # uniqueness / lookup only; the token itself is stored encrypted
    row = PostgresNotificationsCenterDesk(c).select_push_subscriptions({"u": str(user_id), "h": h, "s": str(school_id) if school_id else None})
    if row:
        PostgresNotificationsCenterDesk(c).update_push_subscriptions({"id": str(row[0])})
        return {"id": str(row[0]), "status": "already_subscribed"}
    sid = uuid4()
    sealed = cipher(settings, PUSH_TOKEN).encrypt(body.endpoint, owner=str(sid))
    PostgresNotificationsCenterDesk(c).insert_push_subscriptions({"id": str(sid), "u": str(user_id), "s": str(school_id) if school_id else None, "m": str(membership_id) if membership_id else None,
         "p": body.provider, "h": h, "tok": sealed, "l": body.device_label, "d": str(body.device_id) if body.device_id else None,
         "pf": body.platform, "br": body.browser})
    return {"id": str(sid), "status": "subscribed"}

def _revoke_token_elsewhere(platform_conn, token_h: str, keep_user: UUID, keep_school: UUID | None) -> int:
    """The same browser token now belongs to another account / school: the previous registration stops receiving."""
    return PostgresNotificationsCenterDesk(platform_conn).update_push_subscriptions_2({"h": token_h, "u": str(keep_user), "s": str(keep_school) if keep_school else None})

NO_RECIPIENT = "Aucun destinataire ne correspond actuellement à cette cible."

INDIVIDUAL = ("SCHOOL_USER", "PLATFORM_USER")

def _audience(recipients: list[dict]) -> dict:
    """Deliveries = (account, space) pairs: a member of several schools reads it in each school space.
    People = distinct accounts. Never twice in the same space (unique index on notifications)."""
    return {"deliveries": len(recipients), "people": len({r["user_id"] for r in recipients}),
            "schools": len({r["school_id"] for r in recipients if r["school_id"]})}

def _recipients(c, t) -> list[dict]:
    """(user_id, school_id|None) pairs. Only active accounts, active memberships of ACTIVE schools, and platform
    accounts with an active platform role and not suspended."""
    if t.type == "PLATFORM_ALL":
        rows = PostgresNotificationsCenterDesk(c).run_recipients()
    elif t.type == "PLATFORM_ROLE":
        if not PostgresNotificationsCenterDesk(c).select_rbac_roles({"c": t.role_code}):
            raise Refused("Rôle plateforme actif introuvable", 422)
        rows = PostgresNotificationsCenterDesk(c).run_recipients_2({"c": t.role_code})
    elif t.type == "PLATFORM_USER":
        rows = PostgresNotificationsCenterDesk(c).run_recipients_3({"u": str(t.user_id)})
    elif t.type == "ALL_ACTIVE_SCHOOLS":
        rows = PostgresNotificationsCenterDesk(c).run_recipients_4()
    elif t.type == "SCHOOLS":
        if not t.school_ids:
            raise Refused("Choisissez au moins une école", 422)
        active = {r[0] for r in PostgresNotificationsCenterDesk(c).select_schools({"ids": [str(x) for x in t.school_ids]})}
        if len(active) != len(set(t.school_ids)):
            raise Refused("Toutes les écoles ciblées doivent exister et être actives", 422)
        rows = PostgresNotificationsCenterDesk(c).run_recipients_5({"ids": [str(x) for x in t.school_ids]})
    elif t.type == "SCHOOL_ROLE":
        if not PostgresNotificationsCenterDesk(c).select_rbac_roles_2({"c": t.role_code}):
            raise Refused("Rôle école actif introuvable", 422)
        rows = PostgresNotificationsCenterDesk(c).select_rbac_assignments({"c": t.role_code, "ids": [str(x) for x in t.school_ids]})
    else:  # SCHOOL_USER
        if len(t.school_ids) != 1 or not t.user_id:
            raise Refused("Indiquez l’école et le membre ciblés", 422)
        rows = PostgresNotificationsCenterDesk(c).run_recipients_6({"s": str(t.school_ids[0]), "u": str(t.user_id)})
    out = [dict(r._mapping) for r in rows]
    if not out:
        raise Refused(NO_RECIPIENT, 422)
    if len(out) > MAX_RECIPIENTS:
        raise Refused(f"Trop de destinataires ({len(out)}) : {MAX_RECIPIENTS} au maximum par campagne", 422)
    return out

class AudienceChanged(Exception):
    def __init__(self, audience: dict):
        super().__init__("audience changed")
        self.audience = audience


def platform_inbox_read(c, *, actor, notification_id):
    row = PostgresNotificationsCenterDesk(c).update_notifications({"id": str(notification_id), "u": str(actor.user_id)})
    return row


def platform_inbox_read_all(c, *, actor):
    n = PostgresNotificationsCenterDesk(c).update_notifications_2({"u": str(actor.user_id)})
    return n


def platform_push_subscribe(c, *, actor, body, services):
    out = _subscribe(c, actor.user_id, None, body, services.settings)
    _revoke_token_elsewhere(c, token_hash(body.endpoint), actor.user_id, None)
    return out


def platform_push_revoke(c, *, actor, subscription_id):
    n = PostgresNotificationsCenterDesk(c).update_push_subscriptions_3({"id": str(subscription_id), "u": str(actor.user_id)})
    return n


def school_inbox_read_all(c, *, actor):
    n = PostgresNotificationsCenterDesk(c).update_notifications_3({"u": str(actor.user_id), "s": str(actor.school_id)})
    return n


def school_push_test(c, *, actor):
    n = PostgresNotificationsCenterDesk(c).count_push_subscriptions({"u": str(actor.user_id), "s": str(actor.school_id)})
    if not n:
        raise Refused("Activez d’abord les notifications sur cet appareil", 409)
    out = request_message(c, school_id=actor.school_id, kind="PUSH_TEST", channels=["PUSH"], subject="Notifications EduSync activées",
                          body="Cet appareil recevra les notifications de votre école.",
                          recipients=[Recipient("USER", actor.user_id, None, user_id=actor.user_id)],
                          idempotency_key=f"push-test:{uuid4()}", created_by=actor.user_id, link_path="/")
    return n, out


def school_push_revoke(c, *, actor, subscription_id):
    n = PostgresNotificationsCenterDesk(c).update_push_subscriptions_4({"id": str(subscription_id), "u": str(actor.user_id), "s": str(actor.school_id)})
    return n


def preview_campaign(c, *, body):
    try:
        aud = _audience(_recipients(c, body.target))
    except (NotFound, Refused) as exc:
        if str(exc) == NO_RECIPIENT:
            return {"deliveries": 0, "people": 0, "schools": 0, "message": NO_RECIPIENT}
        raise
    return {**aud, "message": None, "mass": body.target.type not in INDIVIDUAL}


def create_campaign(c, *, actor, body, key, notified, pushed, request_actor, t):
    idem = IdempotentExecutor(PostgresIdempotencyRepository(c))
    
    def action():
        recipients = _recipients(c, t)   # the audience is decided now (snapshot at send time)
        aud = _audience(recipients)
        if body.confirmed_recipients is not None and aud["deliveries"] > body.confirmed_recipients:
            raise AudienceChanged(aud)
        cid = uuid4()
        legacy_school = t.school_ids[0] if t.type == "SCHOOL_USER" else None
        PostgresNotificationsCenterDesk(c).insert_platform_system_notifications({"id": cid, "t": body.title.strip(), "b": body.body.strip(), "sev": body.severity, "scope": t.type, "sid": legacy_school,
             "u": str(actor.user_id), "n": len(recipients), "tj": t.model_dump_json(), "link": body.link_path, "exp": body.expires_at,
             "people": aud["people"]})
        PostgresNotificationsCenterDesk(c).insert_notifications({"cat": f"SYSTEM_{body.severity}", "sev": body.severity, "t": body.title.strip(), "b": body.body.strip(), "cid": cid,
             "link": body.link_path, "exp": body.expires_at,
             "rec": json.dumps([{"user_id": str(r["user_id"]), "school_id": str(r["school_id"]) if r["school_id"] else None} for r in recipients])})
        PostgresAuditRepository(c).append(AuditRecord(
            action="PLATFORM_NOTIFICATION_CAMPAIGN_SENT", entity_type="PlatformSystemNotification", entity_id=cid, actor_user_id=actor.user_id,
            school_id=None, source=actor.source, correlation_id=request_actor.correlation_id, idempotency_key=key,
            new_data={"target": t.model_dump(mode="json"), "severity": body.severity, "recipient_count": len(recipients), "people_count": aud["people"],
                      "confirmed_recipients": body.confirmed_recipients, "title": body.title.strip(),
                      "link_path": body.link_path, "expires_at": body.expires_at.isoformat() if body.expires_at else None}))
        subs = PostgresNotificationsCenterDesk(c).select_push_subscriptions_4({"cid": cid})
        if subs:
            # Push goes through the outbox: one platform message, one recipient per (account, school); the worker
            # only targets that account's devices of that school.
            request_message(c, school_id=None, kind="PLATFORM", channels=["PUSH"], subject=body.title.strip()[:120],
                            body=body.body.strip()[:240], link_path=body.link_path, idempotency_key=f"campaign-push:{cid}", created_by=actor.user_id,
                            recipients=[Recipient("USER", uuid5(NAMESPACE_URL, f"{s['user_id']}:{s['school_id']}"), None, user_id=s["user_id"],
                                                  target_school_id=s["school_id"]) for s in subs])
        pushed.extend(dict(s) for s in subs)
        notified.extend((str(r["user_id"]), str(r["school_id"]) if r["school_id"] else None) for r in recipients)
        return 201, {"id": str(cid), "recipient_count": len(recipients), "people_count": aud["people"], "target": t.type, "severity": body.severity}
    
    result = idem.execute(scope_key="platform", idempotency_key=key, operation="PLATFORM_NOTIFICATION_CAMPAIGN",
                          payload=body.model_dump(mode="json"), school_id=None, actor_user_id=str(actor.user_id), action=action)
    return result
