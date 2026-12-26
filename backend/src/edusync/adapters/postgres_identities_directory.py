"""The accounts of the platform and of the schools in PostgreSQL (read-only, one stable page at a time)."""
from __future__ import annotations

import base64
import json
from uuid import UUID

from sqlalchemy import text

from edusync.modules.platform.application.queries import AccountQueries
from edusync.modules.platform.domain.searches import AccountSearch

_PENDING = """(coalesce(u.must_change_password,false) OR EXISTS (SELECT 1 FROM account_tokens t WHERE t.user_id=u.id
               AND t.purpose='INVITATION' AND t.used_at IS NULL AND t.revoked_at IS NULL AND t.expires_at>now()))"""
_SUSPENDED = "EXISTS (SELECT 1 FROM platform_account_status ps WHERE ps.user_id=u.id AND ps.status='SUSPENDED')"
_DETAIL = ("SELECT u.id, u.full_name, u.email::text AS email, u.active, u.created_at, "
           "coalesce(u.must_change_password,false) must_change_password, "
           "CASE WHEN NOT u.active THEN 'DISABLED' WHEN " + _SUSPENDED + " THEN 'SUSPENDED' WHEN " + _PENDING + " THEN 'PENDING' "
           "ELSE 'ACTIVE' END AS status, "
           "(SELECT max(d.last_seen_at) FROM user_device_sessions d WHERE d.user_id=u.id) last_activity_at "
           "FROM users u WHERE u.id=:u")


_PAGE = """
WITH page AS (
  SELECT u.id, u.full_name, u.email::text AS email, u.active, u.must_change_password
    FROM users u
   WHERE {where}
   ORDER BY lower(u.full_name), u.id
   LIMIT :lim
)
SELECT u.id, u.full_name, u.email, u.active,
       {platform} AS is_platform, {school} AS is_school,
       CASE WHEN NOT u.active THEN 'DISABLED' WHEN {suspended} THEN 'SUSPENDED' WHEN {pending} THEN 'PENDING' ELSE 'ACTIVE' END AS status,
       pr.platform_roles, sr.school_roles, sc.schools_count, fs.first_school_id, fs.first_school_name, fs.first_school_code,
       (SELECT max(d.last_seen_at) FROM user_device_sessions d WHERE d.user_id=u.id) AS last_activity_at
  FROM page u
  LEFT JOIN LATERAL (SELECT coalesce(array_agg(DISTINCT r.label ORDER BY r.label), '{{}}') platform_roles
         FROM rbac_assignments a JOIN rbac_roles r ON r.id=a.role_id AND r.level='PLATFORM'
        WHERE a.user_id=u.id AND a.school_id IS NULL AND a.active) pr ON true
  LEFT JOIN LATERAL (SELECT coalesce(array_agg(DISTINCT r.label ORDER BY r.label), '{{}}') school_roles
         FROM rbac_assignments a JOIN rbac_roles r ON r.id=a.role_id JOIN school_memberships m ON m.id=a.membership_id AND m.active
        WHERE a.user_id=u.id AND a.active) sr ON true
  LEFT JOIN LATERAL (SELECT count(*) schools_count FROM school_memberships m WHERE m.user_id=u.id AND m.active) sc ON true
  LEFT JOIN LATERAL (SELECT s.id first_school_id, s.name first_school_name, s.code first_school_code
         FROM school_memberships m JOIN schools s ON s.id=m.school_id WHERE m.user_id=u.id AND m.active
        ORDER BY lower(s.name), s.id LIMIT 1) fs ON true
 ORDER BY lower(u.full_name), u.id
"""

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


def search_sql(words) -> tuple[list[str], dict]:
    return ([f"{_KEY} LIKE '%' || edusync_search_key(CAST(:w{i} AS text)) || '%'" for i in range(len(words))], {f"w{i}": w for i, w in enumerate(words)})


def filters(search: AccountSearch) -> tuple[list[str], dict]:
    where, params = search_sql(search.words)
    if search.scope:
        where.append(_PLATFORM if search.scope == "PLATFORM" else _SCHOOL)
    if search.status:
        where.append(_STATUS_SQL[search.status])
    if search.school_id:
        where.append("EXISTS (SELECT 1 FROM school_memberships fm WHERE fm.user_id=u.id AND fm.active AND fm.school_id=CAST(:school AS uuid))")
        params["school"] = str(search.school_id)
    if search.role:
        where.append("""EXISTS (SELECT 1 FROM rbac_assignments fa JOIN rbac_roles fr ON fr.id=fa.role_id AND fr.code=:role
                         LEFT JOIN school_memberships fam ON fam.id=fa.membership_id
                         WHERE fa.user_id=u.id AND fa.active AND (fa.school_id IS NULL OR fam.active))""")
        params["role"] = search.role
    if search.active_only:
        where.append(f"u.active AND {_SCHOOL}")
    return where, params


class PostgresAccountDirectory:
    def __init__(self, connection):
        self.connection = connection

    def _run(self, sql, **params):
        return self.connection.execute(text(sql), params)

    def count(self, search):
        where, params = filters(search)
        return int(self._run("SELECT count(*) FROM users u WHERE " + (" AND ".join(where) or "TRUE"), **params).scalar_one())

    def page(self, search, cursor, limit):
        """The details of each account are computed for the page only."""
        where, params = filters(search)
        if key := decode_cursor(cursor):
            where, params = [*where, "(lower(u.full_name), u.id) > (CAST(:k1 AS text), CAST(:kid AS uuid))"], params | key
        sql = _PAGE.format(where=" AND ".join(where) or "TRUE", platform=_PLATFORM, school=_SCHOOL, suspended=_SUSPENDED, pending=_PENDING)
        rows = [dict(r) for r in self._run(sql, **params, lim=limit + 1).mappings()]
        return rows[:limit], encode_cursor(rows[limit - 1]) if len(rows) > limit else None

    def standard_roles(self):
        return [dict(r) for r in self._run("""SELECT code, label, level FROM rbac_roles
        WHERE kind IN ('PLATFORM_STANDARD','SCHOOL_STANDARD') AND status='ACTIVE' ORDER BY level, lower(label)""").mappings()]

    def account(self, user_id):
        row = self._run(_DETAIL, u=str(user_id)).mappings().first()
        return dict(row) if row else None

    def platform_roles(self, user_id):
        return [dict(r) for r in self._run("""SELECT r.code, r.label, a.valid_from AS since
        FROM rbac_assignments a JOIN rbac_roles r ON r.id=a.role_id AND r.level='PLATFORM'
        WHERE a.user_id=:u AND a.school_id IS NULL AND a.active ORDER BY lower(r.label)""", u=str(user_id)).mappings()]

    def memberships(self, user_id):
        return [dict(r) for r in self._run("""SELECT s.id school_id, s.code, s.name, s.status school_status, m.active,
          m.created_at since,
          coalesce((SELECT array_agg(DISTINCT r.label ORDER BY r.label) FROM rbac_assignments a JOIN rbac_roles r ON r.id=a.role_id
                     WHERE a.membership_id=m.id AND a.active), '{}') roles,
          (SELECT max(d.last_seen_at) FROM user_device_sessions d WHERE d.user_id=m.user_id AND d.school_id=m.school_id) last_activity_at
        FROM school_memberships m JOIN schools s ON s.id=m.school_id
        WHERE m.user_id=:u ORDER BY m.active DESC, lower(s.name)""", u=str(user_id)).mappings()]

    def security(self, user_id):
        return self._run("""SELECT
            EXISTS (SELECT 1 FROM user_mfa_factors f WHERE f.user_id=:u AND f.status='ACTIVE') mfa_enrolled,
            (SELECT count(*) FROM user_device_sessions d WHERE d.user_id=:u AND d.revoked_at IS NULL AND d.expires_at>now()) open_sessions""", u=str(user_id)).mappings().one()


def account_queries(connection) -> AccountQueries:
    return AccountQueries(PostgresAccountDirectory(connection))
