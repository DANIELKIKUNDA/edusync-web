"""The schools of the platform in PostgreSQL: directory (stable pages, trigram search), sheet, codes."""
from __future__ import annotations

import base64
import json
from datetime import datetime
from uuid import UUID

from sqlalchemy import text

from edusync.modules.platform.application.queries import SchoolQueries
from edusync.modules.platform.domain.searches import SchoolSearch

_STATUS_ORDER = "CASE s.status WHEN 'ACTIVE' THEN 1 WHEN 'SUSPENDED' THEN 2 ELSE 3 END"

_BASE = f"""
WITH base AS (
  SELECT s.id, s.code, s.name, s.status, s.province, s.city, s.contact_name, s.contact_phone, s.created_at,
         {_STATUS_ORDER} AS status_rank,
         (SELECT count(*) FROM school_memberships m JOIN users u ON u.id=m.user_id WHERE m.school_id=s.id AND m.active AND u.active) AS users_count,
         EXISTS (SELECT 1 FROM school_memberships m2 JOIN rbac_assignments a2 ON a2.membership_id=m2.id AND a2.active
                 JOIN rbac_roles r2 ON r2.id=a2.role_id AND r2.code='ADMIN_SYSTEME_ECOLE' WHERE m2.school_id=s.id) AS has_admin,
         EXISTS (SELECT 1 FROM school_memberships m3 JOIN rbac_assignments a3 ON a3.membership_id=m3.id AND a3.active
                 JOIN rbac_roles r3 ON r3.id=a3.role_id AND r3.code='ADMIN_SYSTEME_ECOLE' JOIN users u3 ON u3.id=m3.user_id
                 WHERE m3.school_id=s.id AND m3.active AND u3.active AND NOT coalesce(u3.must_change_password,false)
                   AND NOT EXISTS (SELECT 1 FROM account_tokens t WHERE t.user_id=u3.id AND t.purpose='INVITATION'
                                   AND t.used_at IS NULL AND t.revoked_at IS NULL AND t.expires_at>now())) AS has_active_admin
    FROM schools s
   WHERE {{search}}
), shaped AS (
  SELECT b.*, CASE WHEN NOT b.has_admin THEN 'ADMIN_MISSING' WHEN NOT b.has_active_admin THEN 'ADMIN_PENDING'
                   WHEN st.has_year AND st.has_classes AND st.has_fees THEN 'COMPLETE' ELSE 'INCOMPLETE' END AS config_state
    FROM base b CROSS JOIN LATERAL platform_school_setup(b.id) st
)
"""

_KEY = "edusync_search_key(s.name || ' ' || s.code || ' ' || coalesce(s.contact_name, ''))"
_ORDER = {
    "name": ("lower(name) ASC, id ASC", "(lower(name), id) > (CAST(:k1 AS text), CAST(:kid AS uuid))"),
    "created": ("created_at DESC, id DESC", "(created_at, id) < (CAST(:k1 AS timestamptz), CAST(:kid AS uuid))"),
    "status": ("status_rank ASC, lower(name) ASC, id ASC",
               "(status_rank, lower(name), id) > (CAST(:k0 AS int), CAST(:k1 AS text), CAST(:kid AS uuid))"),
}


def encode_cursor(sort: str, row: dict) -> str:
    key = {"name": [None, row["name"].lower()], "created": [None, row["created_at"].isoformat()],
           "status": [int(row["status_rank"]), row["name"].lower()]}[sort] + [str(row["id"])]
    return base64.urlsafe_b64encode(json.dumps({"s": sort, "k": key}, separators=(",", ":")).encode()).decode().rstrip("=")


def decode_cursor(sort: str, cursor: str | None) -> dict | None:
    if not cursor:
        return None
    try:
        data = json.loads(base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4)))
        k0, k1, kid = data["k"]
        if data["s"] != sort or not isinstance(k1, str) or not (k0 is None or type(k0) is int):
            raise ValueError
        if sort == "created":
            datetime.fromisoformat(k1)
        return {"k0": k0, "k1": k1, "kid": str(UUID(str(kid)))}
    except Exception as exc:  # noqa: BLE001 — a forged or stale cursor is just refused
        raise ValueError("Curseur de pagination invalide") from exc


def search_sql(words) -> tuple[str, dict]:
    """Served by the trigram index; the words are always bound."""
    if not words:
        return "TRUE", {}
    return " AND ".join(f"{_KEY} LIKE '%' || edusync_search_key(CAST(:w{i} AS text)) || '%'" for i in range(len(words))), {f"w{i}": w for i, w in enumerate(words)}


def _filters(search: SchoolSearch) -> tuple[str, list[str], dict]:
    found, args = search_sql(search.words)
    where = []
    if search.config:
        where.append("config_state = :config")
        args["config"] = search.config
    if search.needs_admin:
        where.append("status = 'ACTIVE' AND NOT has_admin")
    return _BASE.replace("{search}", found + " AND (CAST(:status AS text) IS NULL OR s.status=:status)"), where, args | {"status": search.status or None}


def _where(clauses: list[str]) -> str:
    return " WHERE " + " AND ".join(clauses) if clauses else ""


class PostgresSchoolDirectory:
    def __init__(self, connection):
        self.connection = connection

    def _run(self, sql, **params):
        return self.connection.execute(text(sql), params)

    def count(self, search):
        base, where, args = _filters(search)
        return int(self._run(base + "SELECT count(*) FROM shaped" + _where(where), **args).scalar_one())

    def page(self, search, cursor, limit):
        base, where, args = _filters(search)
        order, after = _ORDER[search.sort]
        if key := decode_cursor(search.sort, cursor):
            where, args = [*where, after], args | key
        rows = [dict(r) for r in self._run(base + "SELECT * FROM shaped" + _where(where) + f" ORDER BY {order} LIMIT :lim", **args, lim=limit + 1).mappings()]
        following = encode_cursor(search.sort, rows[limit - 1]) if len(rows) > limit else None
        return [{k: v for k, v in r.items() if k != "status_rank"} for r in rows[:limit]], following

    def cities_used(self, province):
        return [r[0] for r in self._run("""SELECT city FROM schools WHERE city IS NOT NULL AND btrim(city)<>''
        AND (CAST(:p AS text) IS NULL OR province=:p) GROUP BY city ORDER BY count(*) DESC, city LIMIT 40""", p=province)]

    def school(self, school_id):
        row = self._run("""SELECT id,code,name,status,email,phone,address,city,province,contact_name,contact_function,contact_phone,
        contact_email,created_at,updated_at,version FROM schools WHERE id=:id""", id=school_id).mappings().first()
        return dict(row) if row else None

    def administrators(self, school_id, role):
        return [dict(r) for r in self._run("""SELECT m.id membership_id, u.id user_id, u.full_name, u.email, u.active user_active,
          m.active membership_active, coalesce(u.must_change_password,false) must_change_password,
          EXISTS (SELECT 1 FROM account_tokens t WHERE t.user_id=u.id AND t.purpose='INVITATION' AND t.used_at IS NULL
                  AND t.revoked_at IS NULL AND t.expires_at>now()) invitation_pending,
          (SELECT max(last_seen_at) FROM user_device_sessions d WHERE d.user_id=u.id AND d.school_id=:id) last_seen_at
        FROM school_memberships m JOIN users u ON u.id=m.user_id
        JOIN rbac_assignments a ON a.membership_id=m.id AND a.active JOIN rbac_roles r ON r.id=a.role_id AND r.code=:admin
        WHERE m.school_id=:id ORDER BY m.active DESC, lower(u.full_name)""", id=school_id, admin=role).mappings()]

    def counts(self, school_id):
        return self._run("""SELECT
        (SELECT count(*) FROM school_memberships m JOIN users u ON u.id=m.user_id WHERE m.school_id=:id AND m.active AND u.active) users_active,
        (SELECT count(*) FROM school_memberships m WHERE m.school_id=:id AND NOT m.active) users_disabled,
        (SELECT count(*) FROM account_tokens t WHERE t.school_id=:id AND t.purpose='INVITATION' AND t.used_at IS NULL
           AND t.revoked_at IS NULL AND t.expires_at>now()) invitations_pending,
        (SELECT max(last_seen_at) FROM user_device_sessions WHERE school_id=:id) last_activity_at,
        (SELECT count(*) FROM sync_conflicts WHERE school_id=:id AND status='OPEN') open_conflicts""", id=school_id).mappings().one()

    def setup(self, school_id):
        return self._run("SELECT * FROM platform_school_setup(:id)", id=school_id).mappings().one()

    def history(self, school_id):
        return [dict(r) for r in self._run("""SELECT a.id, a.occurred_at, a.action, a.result, a.reason, u.full_name actor
            FROM audit_events a LEFT JOIN users u ON u.id=a.actor_user_id
            WHERE a.school_id=:id AND (a.action LIKE 'SCHOOL\\_%' ESCAPE '\\' OR a.action LIKE 'PLATFORM\\_%' ESCAPE '\\')
            ORDER BY a.occurred_at DESC, a.id DESC LIMIT 25""", id=school_id).mappings()]


class PostgresSchoolCodes:
    """The numbers come from a database sequence: never twice, even when two schools are created together."""
    def __init__(self, connection):
        self.connection = connection

    def next_number(self):
        return int(self.connection.execute(text("SELECT nextval('school_code_seq')")).scalar_one())

    def taken(self, code):
        return self.connection.execute(text("SELECT 1 FROM schools WHERE code=:c"), {"c": code}).first() is not None


def school_queries(connection) -> SchoolQueries:
    return SchoolQueries(PostgresSchoolDirectory(connection))
