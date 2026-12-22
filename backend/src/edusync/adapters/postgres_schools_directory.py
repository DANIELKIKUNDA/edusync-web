"""SQL of schools_directory.py, moved out of the route (architecture of 20/12/2026)."""
from __future__ import annotations

from sqlalchemy import text


STATUS_ORDER = "CASE s.status WHEN 'ACTIVE' THEN 1 WHEN 'SUSPENDED' THEN 2 ELSE 3 END"

_BASE_TEMPLATE = f"""
WITH base AS (
  SELECT s.id, s.code, s.name, s.status, s.province, s.city, s.contact_name, s.contact_phone, s.created_at,
         {STATUS_ORDER} AS status_rank,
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

class PostgresSchoolsDirectoryDesk:
    def __init__(self, connection):
        self.connection = connection

    def select_next_school_code(self):
        return self.connection.execute(text("SELECT nextval('school_code_seq')")).scalar_one()

    def select_schools(self, params):
        return self.connection.execute(text("SELECT 1 FROM schools WHERE code=:c"), params).first()

    def count_shaped(self, params, *, filt, search):
        base = _BASE_TEMPLATE.replace("{search}", search)
        return self.connection.execute(text(base + "SELECT count(*) FROM shaped" + filt), params).scalar_one()

    def page_shaped(self, params, *, search, where, order):
        base = _BASE_TEMPLATE.replace("{search}", search)
        sql = base + "SELECT * FROM shaped" + ((" WHERE " + " AND ".join(where)) if where else "") + f" ORDER BY {order} LIMIT :lim"
        return self.connection.execute(text(sql), params).mappings()

    def select_schools_2(self, params):
        return self.connection.execute(text("""SELECT city FROM schools WHERE city IS NOT NULL AND btrim(city)<>''
        AND (CAST(:p AS text) IS NULL OR province=:p) GROUP BY city ORDER BY count(*) DESC, city LIMIT 40"""), params)

    def select_schools_3(self, params):
        return self.connection.execute(text("""SELECT id,code,name,status,email,phone,address,city,province,contact_name,contact_function,contact_phone,
        contact_email,created_at,updated_at,version FROM schools WHERE id=:id"""), params).mappings().first()

    def select_account_tokens(self, params):
        return self.connection.execute(text("""SELECT m.id membership_id, u.id user_id, u.full_name, u.email, u.active user_active,
          m.active membership_active, coalesce(u.must_change_password,false) must_change_password,
          EXISTS (SELECT 1 FROM account_tokens t WHERE t.user_id=u.id AND t.purpose='INVITATION' AND t.used_at IS NULL
                  AND t.revoked_at IS NULL AND t.expires_at>now()) invitation_pending,
          (SELECT max(last_seen_at) FROM user_device_sessions d WHERE d.user_id=u.id AND d.school_id=:id) last_seen_at
        FROM school_memberships m JOIN users u ON u.id=m.user_id
        JOIN rbac_assignments a ON a.membership_id=m.id AND a.active JOIN rbac_roles r ON r.id=a.role_id AND r.code=:admin
        WHERE m.school_id=:id ORDER BY m.active DESC, lower(u.full_name)"""), params).mappings()

    def count_school_memberships(self, params):
        return self.connection.execute(text("""SELECT
        (SELECT count(*) FROM school_memberships m JOIN users u ON u.id=m.user_id WHERE m.school_id=:id AND m.active AND u.active) users_active,
        (SELECT count(*) FROM school_memberships m WHERE m.school_id=:id AND NOT m.active) users_disabled,
        (SELECT count(*) FROM account_tokens t WHERE t.school_id=:id AND t.purpose='INVITATION' AND t.used_at IS NULL
           AND t.revoked_at IS NULL AND t.expires_at>now()) invitations_pending,
        (SELECT max(last_seen_at) FROM user_device_sessions WHERE school_id=:id) last_activity_at,
        (SELECT count(*) FROM sync_conflicts WHERE school_id=:id AND status='OPEN') open_conflicts"""), params).mappings().one()

    def select_platform_school_setup(self, params):
        return self.connection.execute(text("SELECT * FROM platform_school_setup(:id)"), params).mappings().one()

    def select_audit_events(self, params):
        return self.connection.execute(text("""SELECT a.id, a.occurred_at, a.action, a.result, a.reason, u.full_name actor
            FROM audit_events a LEFT JOIN users u ON u.id=a.actor_user_id
            WHERE a.school_id=:id AND (a.action LIKE 'SCHOOL\\_%' ESCAPE '\\' OR a.action LIKE 'PLATFORM\\_%' ESCAPE '\\')
            ORDER BY a.occurred_at DESC, a.id DESC LIMIT 25"""), params).mappings()
