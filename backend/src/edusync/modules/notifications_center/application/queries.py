"""Read side of notifications_center (lifted from the routes, architecture of 20/12/2026)."""
from __future__ import annotations

from edusync.adapters.postgres_notifications_center import PostgresNotificationsCenterDesk
from edusync.shared.application.errors import NotFound, Refused
from edusync.modules.notifications_center.application.commands import _cursor, _inbox


def platform_inbox(c, *, actor, cursor_at, cursor_id, limit, sev, st):
    return _inbox(c, actor.user_id, None, st, sev, limit, _cursor(cursor_at, cursor_id), cursor_id)


def platform_push_list(c, *, actor):
    rows = PostgresNotificationsCenterDesk(c).select_push_subscriptions_2({"u": str(actor.user_id)})
    return rows


def school_inbox(c, *, actor, cursor_at, cursor_id, limit, sev, st):
    return _inbox(c, actor.user_id, actor.school_id, st, sev, limit, _cursor(cursor_at, cursor_id), cursor_id)


def school_push_list(c, *, actor):
    rows = PostgresNotificationsCenterDesk(c).select_push_subscriptions_3({"u": str(actor.user_id), "s": str(actor.school_id)})
    return rows


def list_campaigns(c, *, key, limit, offset, params, where):
    total = int(PostgresNotificationsCenterDesk(c).count_platform_system_notifications(params, where=where))
    page_where = list(where) + (["(p.created_at, p.id) < (CAST(:ca AS timestamptz), CAST(:cid AS uuid))"] if key else [])
    rows = PostgresNotificationsCenterDesk(c).run_list_campaigns(params | (key or {}) | {"lim": limit + 1, "off": max(0, offset)}, key=key, page_where=page_where)
    return rows, total


def campaign_authors(c):
    rows = PostgresNotificationsCenterDesk(c).select_platform_system_notifications()
    return rows


def campaign_detail(c, *, campaign_id):
    row = PostgresNotificationsCenterDesk(c).run_campaign_detail({"id": str(campaign_id)})
    if not row:
        raise NotFound("Notification introuvable")
    tj = row["target_json"] or {}
    described: dict = {"type": row["target_scope"]}
    ids = [str(x) for x in (tj.get("school_ids") or [])]
    if ids:
        described["schools"] = [dict(r) for r in PostgresNotificationsCenterDesk(c).select_schools_2({"ids": ids})]
        described["schools_total"] = len(ids)
    if tj.get("role_code"):
        described["role"] = PostgresNotificationsCenterDesk(c).select_rbac_roles_3({"c": tj["role_code"]}) or tj["role_code"]
    if tj.get("user_id"):
        described["user"] = PostgresNotificationsCenterDesk(c).select_users({"u": str(tj["user_id"])})
    audit_id = PostgresNotificationsCenterDesk(c).select_audit_events({"id": str(campaign_id)})
    return audit_id, described, row
