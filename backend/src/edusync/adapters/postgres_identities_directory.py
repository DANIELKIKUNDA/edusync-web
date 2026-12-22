"""SQL of identities_directory.py, moved out of the route (architecture of 20/12/2026)."""
from __future__ import annotations

from sqlalchemy import text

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

class PostgresIdentitiesDirectoryDesk:
    def __init__(self, connection):
        self.connection = connection

    def count_users(self, params, *, where):
        return self.connection.execute(text("SELECT count(*) FROM users u WHERE " + (" AND ".join(where) or "TRUE")), params).scalar_one()

    def page_identities(self, params, *, where, platform, school):
        sql = _PAGE.format(where=where, platform=platform, school=school, suspended=_SUSPENDED, pending=_PENDING)
        return self.connection.execute(text(sql), params).mappings()

    def select_rbac_roles(self):
        return self.connection.execute(text("""SELECT code, label, level FROM rbac_roles
        WHERE kind IN ('PLATFORM_STANDARD','SCHOOL_STANDARD') AND status='ACTIVE' ORDER BY level, lower(label)""")).mappings()

    def _detail(self, params):
        return self.connection.execute(text(_DETAIL), params).mappings().first()

    def select_rbac_assignments(self, params):
        return self.connection.execute(text("""SELECT r.code, r.label, a.valid_from AS since
        FROM rbac_assignments a JOIN rbac_roles r ON r.id=a.role_id AND r.level='PLATFORM'
        WHERE a.user_id=:u AND a.school_id IS NULL AND a.active ORDER BY lower(r.label)"""), params).mappings()

    def select_rbac_assignments_2(self, params):
        return self.connection.execute(text("""SELECT s.id school_id, s.code, s.name, s.status school_status, m.active,
          m.created_at since,
          coalesce((SELECT array_agg(DISTINCT r.label ORDER BY r.label) FROM rbac_assignments a JOIN rbac_roles r ON r.id=a.role_id
                     WHERE a.membership_id=m.id AND a.active), '{}') roles,
          (SELECT max(d.last_seen_at) FROM user_device_sessions d WHERE d.user_id=m.user_id AND d.school_id=m.school_id) last_activity_at
        FROM school_memberships m JOIN schools s ON s.id=m.school_id
        WHERE m.user_id=:u ORDER BY m.active DESC, lower(s.name)"""), params).mappings()

    def count_user_mfa_factors(self, params):
        return self.connection.execute(text("""SELECT
            EXISTS (SELECT 1 FROM user_mfa_factors f WHERE f.user_id=:u AND f.status='ACTIVE') mfa_enrolled,
            (SELECT count(*) FROM user_device_sessions d WHERE d.user_id=:u AND d.revoked_at IS NULL AND d.expires_at>now()) open_sessions"""), params).mappings().one()
