"""Annuaire « Utilisateurs & accès » of the platform (lot 2026-10): a read-only, cross-cutting directory of identities.

What it aggregates (audited, not assumed):
  - platform accounts: an active platform role assignment (rbac_assignments.school_id IS NULL, role level PLATFORM);
  - school accounts: an active membership in a school (school_memberships.active);
  an account may hold both. Managing them stays where it already lives: Équipe plateforme (platform roles, security),
  the school sheet (school administrator) and the school space (local business roles).

Definitions:
  scope            PLATFORM / SCHOOL / BOTH / NONE (no active platform role nor active school membership)
  status           DISABLED (account deactivated) > SUSPENDED (platform access suspended, platform_account_status)
                   > PENDING (first sign-in not done: temporary password to change or e-mail invitation not accepted)
                   > ACTIVE
  last_activity_at most recent activity of a device session of the account, platform or school (user_device_sessions)
"""
from __future__ import annotations

import base64
import json
import re
from uuid import UUID
from edusync.adapters.postgres_identities_directory import _PENDING, _SUSPENDED, PostgresIdentitiesDirectoryDesk


SCOPES = ("PLATFORM", "SCHOOL")
STATUSES = ("ACTIVE", "PENDING", "SUSPENDED", "DISABLED")
MAX_TERMS = 5
_KEY = "edusync_search_key(u.full_name || ' ' || u.email::text)"

_PLATFORM = """EXISTS (SELECT 1 FROM rbac_assignments pa JOIN rbac_roles pr ON pr.id=pa.role_id AND pr.level='PLATFORM'
                WHERE pa.user_id=u.id AND pa.school_id IS NULL AND pa.active)"""
_SCHOOL = "EXISTS (SELECT 1 FROM school_memberships sm WHERE sm.user_id=u.id AND sm.active)"
_STATUS_SQL = {
    "DISABLED": "NOT u.active",
    "SUSPENDED": f"u.active AND {_SUSPENDED}",
    "PENDING": f"u.active AND NOT {_SUSPENDED} AND {_PENDING}",
    "ACTIVE": f"u.active AND NOT {_SUSPENDED} AND NOT {_PENDING}",
}


def _search(q: str | None) -> tuple[list[str], dict]:
    words = [w for w in re.split(r"[\s\-'’.,;:/]+", q or "") if w][:MAX_TERMS]
    return ([f"{_KEY} LIKE '%' || edusync_search_key(CAST(:w{i} AS text)) || '%'" for i in range(len(words))],
            {f"w{i}": w for i, w in enumerate(words)})


def encode_cursor(row: dict) -> str:
    return base64.urlsafe_b64encode(json.dumps([row["full_name"].lower(), str(row["id"])]).encode()).decode().rstrip("=")


def decode_cursor(cursor: str | None) -> dict | None:
    if not cursor:
        return None
    try:
        k1, kid = json.loads(base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4)))
        if not isinstance(k1, str):
            raise ValueError
        return {"k1": k1, "kid": str(UUID(str(kid)))}
    except Exception as exc:  # noqa: BLE001 — a forged or stale cursor is just refused
        raise ValueError("Curseur de pagination invalide") from exc


def _filters(q, scope, status, school_id, role, active_only) -> tuple[list[str], dict]:
    where, params = _search(q)
    if scope == "PLATFORM":
        where.append(_PLATFORM)
    elif scope == "SCHOOL":
        where.append(_SCHOOL)
    if status:
        where.append(_STATUS_SQL[status])
    if school_id:
        where.append("EXISTS (SELECT 1 FROM school_memberships fm WHERE fm.user_id=u.id AND fm.active AND fm.school_id=CAST(:school AS uuid))")
        params["school"] = str(school_id)
    if role:
        where.append("""EXISTS (SELECT 1 FROM rbac_assignments fa JOIN rbac_roles fr ON fr.id=fa.role_id AND fr.code=:role
                         LEFT JOIN school_memberships fam ON fam.id=fa.membership_id
                         WHERE fa.user_id=u.id AND fa.active AND (fa.school_id IS NULL OR fam.active))""")
        params["role"] = role
    if active_only:   # same definition as the dashboard KPI "Accès actifs"
        where.append(f"u.active AND {_SCHOOL}")
    return where, params




def list_identities(c, *, q: str | None, scope: str | None, status: str | None, school_id, role: str | None, active_only: bool,
                    cursor: str | None, limit: int) -> dict:
    """One page (keyset on lower(full_name), id) with its total; per-row details are computed for the page only."""
    where, params = _filters(q, scope, status, school_id, role, active_only)
    total = int(PostgresIdentitiesDirectoryDesk(c).count_users(params, where=where))
    page_where = list(where)
    key = decode_cursor(cursor)
    if key:
        page_where.append("(lower(u.full_name), u.id) > (CAST(:k1 AS text), CAST(:kid AS uuid))")
        params |= key
    rows = [dict(r) for r in PostgresIdentitiesDirectoryDesk(c).page_identities(
        params | {"lim": limit + 1}, where=" AND ".join(page_where) or "TRUE", platform=_PLATFORM, school=_SCHOOL)]
    more = len(rows) > limit
    rows = rows[:limit]
    for r in rows:
        r["scope"] = "BOTH" if r["is_platform"] and r["is_school"] else "PLATFORM" if r["is_platform"] else "SCHOOL" if r["is_school"] else "NONE"
        r["platform_roles"] = list(r["platform_roles"] or [])
        r["school_roles"] = list(r["school_roles"] or [])
        r["schools_count"] = int(r["schools_count"] or 0)
    return {"items": rows, "total": total, "has_more": more, "next_cursor": encode_cursor(rows[-1]) if more and rows else None, "limit": limit}


def filter_roles(c) -> list[dict]:
    """Standard roles (platform and school) that can be used as a filter: the custom roles stay searchable by account."""
    return [dict(r) for r in PostgresIdentitiesDirectoryDesk(c).select_rbac_roles()]


def identity_detail(c, user_id, *, can_security: bool) -> dict | None:
    u = PostgresIdentitiesDirectoryDesk(c)._detail({"u": str(user_id)})
    if not u:
        return None
    platform_roles = [dict(r) for r in PostgresIdentitiesDirectoryDesk(c).select_rbac_assignments({"u": str(user_id)})]
    memberships = [dict(r) for r in PostgresIdentitiesDirectoryDesk(c).select_rbac_assignments_2({"u": str(user_id)})]
    for m in memberships:
        m["roles"] = list(m["roles"] or [])
    active_memberships = [m for m in memberships if m["active"]]
    scope = ("BOTH" if platform_roles and active_memberships else "PLATFORM" if platform_roles
             else "SCHOOL" if active_memberships else "NONE")
    security = None
    if can_security:   # same information as Équipe plateforme (second-factor status, open sessions), never a secret
        security = dict(PostgresIdentitiesDirectoryDesk(c).count_user_mfa_factors({"u": str(user_id)}))
    return {**dict(u), "scope": scope, "platform_roles": platform_roles, "memberships": memberships, "security": security}
