"""SQL of router.py, moved out of the route (architecture of 20/12/2026)."""
from __future__ import annotations

from sqlalchemy import text

_MEMBER = """EXISTS (SELECT 1 FROM rbac_assignments ma JOIN rbac_roles mr ON mr.id=ma.role_id
                WHERE ma.user_id=u.id AND ma.school_id IS NULL AND ma.active AND mr.level='PLATFORM')"""
_INVITATION_STATE = """(SELECT CASE WHEN bool_or(t.used_at IS NOT NULL) THEN 'ACCEPTED'
           WHEN bool_or(t.used_at IS NULL AND t.revoked_at IS NULL AND t.expires_at>now()) THEN 'PENDING'
           WHEN count(*)>0 THEN 'EXPIRED' END
      FROM account_tokens t WHERE t.user_id={u} AND t.purpose='INVITATION' AND t.school_id IS NULL)"""


_USERS_PAGE = """
WITH page AS (
  SELECT u.id, u.email::text AS email, u.full_name, u.active AS account_active, u.created_at, u.must_change_password
    FROM users u WHERE {where} ORDER BY lower(u.full_name), u.id LIMIT :lim
)
SELECT u.id, u.email, u.full_name, u.account_active, u.created_at,
       coalesce(ps.status,'ACTIVE') AS platform_status,
       CASE WHEN NOT u.account_active THEN 'DISABLED' WHEN coalesce(ps.status,'ACTIVE')='SUSPENDED' THEN 'SUSPENDED'
            WHEN {pending} THEN 'PENDING' ELSE 'ACTIVE' END AS status,
       rl.roles, rl.role_labels, gr.grants_count,
       (SELECT max(d.last_seen_at) FROM user_device_sessions d WHERE d.user_id=u.id AND d.school_id IS NULL) AS last_activity,
       EXISTS (SELECT 1 FROM user_mfa_factors f WHERE f.user_id=u.id AND f.status='ACTIVE') AS mfa_enrolled,
       {invitation} AS invitation_state
  FROM page u
  LEFT JOIN platform_account_status ps ON ps.user_id=u.id
  LEFT JOIN LATERAL (SELECT coalesce(array_agg(r.code ORDER BY lower(r.label)) FILTER (WHERE r.status='ACTIVE'), '{{}}') roles,
                            coalesce(array_agg(r.label ORDER BY lower(r.label)) FILTER (WHERE r.status='ACTIVE'), '{{}}') role_labels
         FROM rbac_assignments a JOIN rbac_roles r ON r.id=a.role_id
        WHERE a.user_id=u.id AND a.school_id IS NULL AND a.active AND r.level='PLATFORM') rl ON true
  LEFT JOIN LATERAL (SELECT count(*) grants_count FROM platform_capability_grants g
        WHERE g.user_id=u.id AND g.active AND (g.valid_until IS NULL OR g.valid_until>now())) gr ON true
 ORDER BY lower(u.full_name), u.id
"""

class PostgresPlatformTeamDesk:
    def __init__(self, connection):
        self.connection = connection

    def select_audit_events(self, params):
        return self.connection.execute(text("""SELECT new_json FROM audit_events WHERE idempotency_key=:k AND action=:a AND actor_user_id=:u
        ORDER BY occurred_at LIMIT 1"""), params).first()

    def select_capability_catalog(self):
        return self.connection.execute(text("""SELECT cc.code, cc.label, cc.group_name, cc.risk, cc.sensitive,
          (rc.capability_code IS NOT NULL) AS reserved, rc.reason AS reserved_reason
        FROM capability_catalog cc LEFT JOIN platform_reserved_capabilities rc ON rc.capability_code=cc.code
        WHERE cc.scope_types ? 'PLATFORM' ORDER BY cc.code""")).mappings().all()

    def platform_role(self, params, *, by_id: bool):
        sql = """SELECT r.id, r.code, r.label, r.description, r.kind, r.status, r.version, r.created_at, r.updated_at,
          r.archived_at, r.cloned_from_role_id, coalesce(array_agg(rc.capability_code ORDER BY rc.capability_code)
          FILTER (WHERE rc.capability_code IS NOT NULL), '{}') AS capabilities
        FROM rbac_roles r LEFT JOIN rbac_role_capabilities rc ON rc.role_id=r.id
        WHERE r.level='PLATFORM' AND """ + ("r.id=:v" if by_id else "r.code=:v") + " GROUP BY r.id"
        return self.connection.execute(text(sql), params).mappings().first()

    def select_rbac_roles(self, params):
        return self.connection.execute(text("SELECT 1 FROM rbac_roles WHERE id=:id FOR UPDATE"), params)

    def count_rbac_assignments(self, params):
        return self.connection.execute(text("""SELECT count(DISTINCT a.user_id) FROM rbac_assignments a JOIN rbac_roles r ON r.id=a.role_id
        JOIN users u ON u.id=a.user_id LEFT JOIN platform_account_status ps ON ps.user_id=a.user_id
        WHERE r.code=:m AND r.level='PLATFORM' AND r.status='ACTIVE' AND a.school_id IS NULL AND a.active
          AND a.valid_from<=now() AND (a.valid_until IS NULL OR a.valid_until>now()) AND u.active
          AND coalesce(ps.status,'ACTIVE')='ACTIVE' AND (CAST(:x AS uuid) IS NULL OR a.user_id<>:x)"""), params).scalar_one()

    def update_user_device_sessions(self, params):
        return self.connection.execute(text("""UPDATE user_device_sessions SET revoked_at=coalesce(revoked_at,now()),revoked_reason=coalesce(revoked_reason,:r)
        WHERE user_id=:u AND school_id IS NULL AND revoked_at IS NULL"""), params).rowcount

    def update_platform_capability_grants(self):
        return self.connection.execute(text("""UPDATE platform_capability_grants SET active=false, ended_at=now(), end_kind='EXPIRED',
          end_reason='Échéance atteinte', version=version+1
        WHERE active AND valid_until IS NOT NULL AND valid_until<=now()
        RETURNING user_id, capability_code, valid_until""")).mappings().all()

    def update_platform_capability_grants_2(self, params):
        return self.connection.execute(text("""UPDATE platform_capability_grants SET active=false, ended_at=now(), ended_by_user_id=:by,
          end_kind=:k, end_reason=:r, version=version+1 WHERE user_id=:u AND active RETURNING capability_code"""), params).scalars()

    def select_rbac_assignments(self, params):
        return self.connection.execute(text("""SELECT r.code FROM rbac_assignments a JOIN rbac_roles r ON r.id=a.role_id
        WHERE a.user_id=:u AND a.school_id IS NULL AND a.active AND r.level='PLATFORM' AND r.status='ACTIVE'
          AND a.valid_from<=now() AND (a.valid_until IS NULL OR a.valid_until>now()) ORDER BY r.code"""), params).scalars()

    def select_rbac_assignments_2(self, params):
        return self.connection.execute(text("""SELECT 1 FROM rbac_assignments a JOIN rbac_roles r ON r.id=a.role_id
        WHERE a.user_id=:u AND a.school_id IS NULL AND a.active AND r.level='PLATFORM' LIMIT 1"""), params).first()

    def select_rbac_roles_2(self, params):
        return self.connection.execute(text("""SELECT r.code, r.label, coalesce(array_agg(rc.capability_code) FILTER (WHERE rc.capability_code IS NOT NULL), '{}') caps
        FROM rbac_roles r LEFT JOIN rbac_role_capabilities rc ON rc.role_id=r.id
        WHERE r.level='PLATFORM' AND r.code = ANY(:codes) GROUP BY r.code, r.label"""), params).mappings().all()

    def select_platform_capability_grants(self, params):
        return self.connection.execute(text("""SELECT g.capability_code, g.valid_from, g.valid_until, g.reason, g.created_at,
          u.full_name AS granted_by FROM platform_capability_grants g LEFT JOIN users u ON u.id=g.granted_by_user_id
        WHERE g.user_id=:u AND g.active AND (g.valid_until IS NULL OR g.valid_until>now()) ORDER BY g.capability_code"""), params).mappings()

    def select_users(self, params):
        return self.connection.execute(text("SELECT id, email, full_name FROM users WHERE id=:u"), params).mappings().one()

    def select_rbac_assignments_3(self, params):
        return self.connection.execute(text("""SELECT r.code, r.label, r.kind FROM rbac_assignments a JOIN rbac_roles r ON r.id=a.role_id
            WHERE a.user_id=:u AND a.school_id IS NULL AND a.active AND r.level='PLATFORM' AND r.status='ACTIVE'
              AND a.valid_from<=now() AND (a.valid_until IS NULL OR a.valid_until>now()) ORDER BY r.label"""), params).mappings().all()

    def select_user_avatars(self, params):
        return self.connection.execute(text("SELECT sha256 FROM user_avatars WHERE user_id=:u"), params).scalar()

    def select_rbac_roles_3(self):
        return self.connection.execute(text("""SELECT r.id, r.code, r.label, r.description, r.kind, r.status, r.version, r.updated_at, r.archived_at,
              coalesce(array_agg(DISTINCT rc.capability_code) FILTER (WHERE rc.capability_code IS NOT NULL), '{}') AS capabilities,
              count(DISTINCT a.user_id) FILTER (WHERE a.active AND a.school_id IS NULL) AS active_users
            FROM rbac_roles r LEFT JOIN rbac_role_capabilities rc ON rc.role_id=r.id LEFT JOIN rbac_assignments a ON a.role_id=r.id
            WHERE r.level='PLATFORM' GROUP BY r.id ORDER BY (r.kind='PLATFORM_STANDARD') DESC, r.status, lower(r.label)""")).mappings().all()

    def insert_rbac_roles(self, params):
        return self.connection.execute(text("""INSERT INTO rbac_roles(code,label,description,level,kind,status,created_by_user_id)
                VALUES(:c,:l,:d,'PLATFORM','PLATFORM_CUSTOM','DRAFT',:u) RETURNING id"""), params).scalar_one()

    def insert_rbac_role_capabilities(self, params):
        return self.connection.execute(text("INSERT INTO rbac_role_capabilities(role_id,capability_code) VALUES(:r,:c)"), params)

    def count_rbac_assignments_2(self, params):
        return self.connection.execute(text("SELECT count(DISTINCT user_id) FROM rbac_assignments WHERE role_id=:r AND active AND school_id IS NULL"), params).scalar_one()

    def update_rbac_roles(self, params):
        return self.connection.execute(text("UPDATE rbac_roles SET label=:l, description=:d, version=version+1, updated_at=now() WHERE id=:id"), params)

    def delete_rbac_role_capabilities(self, params):
        return self.connection.execute(text("DELETE FROM rbac_role_capabilities WHERE role_id=:id"), params)

    def count_rbac_assignments_3(self, params):
        return self.connection.execute(text("SELECT count(*) FROM rbac_assignments WHERE role_id=:r AND active AND school_id IS NULL"), params).scalar_one()

    def update_rbac_roles_2(self, params):
        return self.connection.execute(text("""UPDATE rbac_roles SET status=CAST(:s AS varchar), version=version+1, updated_at=now(),
            archived_at=CASE WHEN CAST(:s AS varchar)='ARCHIVED' THEN now() ELSE archived_at END WHERE id=:id"""), params)

    def select_rbac_assignments_4(self, params):
        return self.connection.execute(text("SELECT DISTINCT user_id FROM rbac_assignments WHERE role_id=:r AND active AND school_id IS NULL"), params).scalars().all()

    def select_platform_reserved_capabilities(self):
        return self.connection.execute(text("SELECT capability_code FROM platform_reserved_capabilities")).scalars()

    def insert_rbac_roles_2(self, params):
        return self.connection.execute(text("""INSERT INTO rbac_roles(code,label,description,level,kind,status,created_by_user_id,cloned_from_role_id)
                VALUES(:c,:l,:d,'PLATFORM','PLATFORM_CUSTOM','DRAFT',:u,:src) RETURNING id"""), params).scalar_one()

    def select_rbac_assignments_5(self, params):
        return self.connection.execute(text("""SELECT r.code, r.label, r.kind, r.status, a.active, a.created_at, a.reason
        FROM rbac_assignments a JOIN rbac_roles r ON r.id=a.role_id
        WHERE a.user_id=:u AND a.school_id IS NULL AND r.level='PLATFORM' ORDER BY a.active DESC, r.label"""), params).mappings()

    def count_users(self, params, *, where):
        return self.connection.execute(text("SELECT count(*) FROM users u WHERE " + " AND ".join(where)), params).scalar_one()

    def page_team_users(self, params, *, where, pending):
        sql = _USERS_PAGE.format(where=where, pending=pending, invitation=_INVITATION_STATE.replace("{u}", "u.id"))
        return self.connection.execute(text(sql), params).mappings()

    def count_school_memberships(self, params, *, where):
        return self.connection.execute(text("""SELECT u.id, u.full_name, u.email::text AS email, u.active,
              (SELECT count(*) FROM school_memberships m WHERE m.user_id=u.id AND m.active) AS schools_count,
              (SELECT s.name FROM school_memberships m JOIN schools s ON s.id=m.school_id WHERE m.user_id=u.id AND m.active
                ORDER BY lower(s.name) LIMIT 1) AS first_school
            FROM users u WHERE """ + " AND ".join(where) + " AND NOT " + _MEMBER + """
            ORDER BY lower(u.full_name), u.id LIMIT 10"""), params).mappings().all()

    def select_rbac_assignments_6(self, params):
        return self.connection.execute(text("""SELECT id, active FROM rbac_assignments WHERE user_id=:u AND role_id=:r AND school_id IS NULL
            ORDER BY created_at DESC LIMIT 1 FOR UPDATE"""), params).mappings().first()

    def update_rbac_assignments(self, params):
        return self.connection.execute(text("""UPDATE rbac_assignments SET active=true, valid_from=now(), valid_until=NULL, granted_by_user_id=:by, reason=:reason,
                version=version+1, updated_at=now() WHERE id=:id"""), params)

    def insert_rbac_assignments(self, params):
        return self.connection.execute(text("INSERT INTO rbac_assignments(user_id,role_id,granted_by_user_id,reason) VALUES(:u,:r,:by,:reason) RETURNING id"), params).scalar_one()

    def insert_rbac_assignment_scopes(self, params):
        return self.connection.execute(text("INSERT INTO rbac_assignment_scopes(assignment_id,scope_type,scope_value) VALUES(:id,'PLATFORM',NULL)"), params)

    def update_users(self, params):
        return self.connection.execute(text("UPDATE users SET is_platform_admin=true WHERE id=:u"), params)

    def insert_platform_account_status(self, params):
        return self.connection.execute(text("""INSERT INTO platform_account_status(user_id,status,reason,changed_by_user_id) VALUES(:u,'ACTIVE',:r,:by)
        ON CONFLICT (user_id) DO UPDATE SET status='ACTIVE', reason=EXCLUDED.reason, changed_by_user_id=EXCLUDED.changed_by_user_id,
          changed_at=now(), version=platform_account_status.version+1"""), params)

    def select_users_2(self, params):
        return self.connection.execute(text("SELECT 1 FROM users WHERE lower(email::text)=:e"), params).first()

    def insert_users(self, params):
        return self.connection.execute(text("""INSERT INTO users(email,full_name,password_hash,active,is_platform_admin,must_change_password,password_set_by)
                VALUES(:e,:n,:p,true,true,:mcp,'PLATFORM') RETURNING id"""), params).scalar_one()

    def select_users_3(self, params):
        return self.connection.execute(text("SELECT id, full_name, email::text AS email, active FROM users WHERE id=:u FOR UPDATE"), params).mappings().first()

    def count_school_memberships_2(self, params):
        return self.connection.execute(text("SELECT count(*) FROM school_memberships WHERE user_id=:u AND active"), params).scalar_one()

    def select_team_remove_access(self):
        return self.connection.execute(text("SELECT pg_advisory_xact_lock(hashtext('edusync:platform:managers'))"))

    def select_users_4(self, params):
        return self.connection.execute(text("SELECT 1 FROM users WHERE id=:u FOR UPDATE"), params)

    def update_rbac_assignments_2(self, params):
        return self.connection.execute(text("""UPDATE rbac_assignments a SET active=false, reason=:r, version=a.version+1, updated_at=now()
            FROM rbac_roles r WHERE r.id=a.role_id AND r.level='PLATFORM' AND a.user_id=:u AND a.school_id IS NULL AND a.active
            RETURNING r.code"""), params).scalars()

    def update_users_2(self, params):
        return self.connection.execute(text("UPDATE users SET is_platform_admin=false WHERE id=:u"), params)

    def update_account_tokens(self, params):
        return self.connection.execute(text("""UPDATE account_tokens SET revoked_at=now(), revoked_reason='PLATFORM_ACCESS_REVOKED'
            WHERE user_id=:u AND purpose='INVITATION' AND school_id IS NULL AND used_at IS NULL AND revoked_at IS NULL"""), params).rowcount

    def select_team_resend_invitation(self, params):
        return self.connection.execute(text("SELECT " + _INVITATION_STATE.replace("{u}", "CAST(:u AS uuid)")), params).scalar()

    def select_users_5(self, params):
        return self.connection.execute(text("""SELECT 1 FROM users u LEFT JOIN platform_account_status ps ON ps.user_id=u.id
            WHERE u.id=:u AND (NOT u.active OR coalesce(ps.status,'ACTIVE')='SUSPENDED')"""), params).first()

    def insert_platform_capability_grants(self, params):
        return self.connection.execute(text("""INSERT INTO platform_capability_grants(user_id, capability_code, valid_until, granted_by_user_id, reason)
            VALUES(:u, :c, :until, :by, :r)"""), params)

    def update_platform_capability_grants_3(self, params):
        return self.connection.execute(text("""UPDATE platform_capability_grants SET active=false, ended_at=now(), ended_by_user_id=:by, end_kind='REVOKED',
              end_reason=:r, version=version+1 WHERE user_id=:u AND capability_code=:c AND active"""), params).rowcount

    def select_users_6(self, params):
        return self.connection.execute(text("""SELECT u.id, u.email, u.full_name, u.active AS account_active, u.created_at,
              coalesce(ps.status,'ACTIVE') AS platform_status, ps.reason AS status_reason, ps.changed_at AS status_changed_at
            FROM users u LEFT JOIN platform_account_status ps ON ps.user_id=u.id WHERE u.id=:u"""), params).mappings().first()

    def count_user_device_sessions(self, params):
        return self.connection.execute(text("SELECT coalesce(u.must_change_password,false) must_change_password, " + _INVITATION_STATE.replace("{u}", "u.id")
                               + " AS invitation_state, (SELECT max(d.last_seen_at) FROM user_device_sessions d WHERE d.user_id=u.id AND d.school_id IS NULL) last_activity, "
                               + "(SELECT count(*) FROM school_memberships m WHERE m.user_id=u.id AND m.active) school_memberships FROM users u WHERE u.id=:u"), params).mappings().one()

    def select_audit_events_2(self, params):
        return self.connection.execute(text("""SELECT a.occurred_at, a.action, u.full_name AS actor FROM audit_events a LEFT JOIN users u ON u.id=a.actor_user_id
            WHERE a.entity_id=:u AND a.action IN ('PLATFORM_ROLE_ASSIGNED','PLATFORM_ROLE_REVOKED','PLATFORM_CAPABILITY_GRANTED',
              'PLATFORM_CAPABILITY_REVOKED','PLATFORM_CAPABILITY_GRANT_EXPIRED','PLATFORM_USER_CREATED','PLATFORM_MEMBER_ADDED','PLATFORM_ACCESS_REVOKED')
            ORDER BY a.occurred_at DESC LIMIT 1"""), params).mappings().first()

    def select_user_device_sessions(self, params):
        return self.connection.execute(text("""SELECT id, label, created_at, last_seen_at FROM user_device_sessions
            WHERE user_id=:u AND school_id IS NULL AND revoked_at IS NULL ORDER BY last_seen_at DESC LIMIT 50"""), params).mappings()

    def select_audit_events_3(self, params):
        return self.connection.execute(text("""SELECT a.occurred_at, a.action, a.reason, u.full_name AS actor FROM audit_events a
            LEFT JOIN users u ON u.id=a.actor_user_id WHERE a.entity_id=:u OR (a.actor_user_id=:u AND a.entity_type='UserSecurity')
            ORDER BY a.occurred_at DESC LIMIT 30"""), params).mappings()

    def select_users_7(self, params):
        return self.connection.execute(text("SELECT 1 FROM users WHERE id=:u AND active"), params).first()

    def select_rbac_assignments_7(self, params):
        return self.connection.execute(text("SELECT id, active FROM rbac_assignments WHERE user_id=:u AND role_id=:r AND school_id IS NULL ORDER BY created_at DESC LIMIT 1 FOR UPDATE"), params).mappings().first()

    def select_rbac_assignments_8(self, params):
        return self.connection.execute(text("""SELECT a.id FROM rbac_assignments a JOIN rbac_roles r ON r.id=a.role_id
            WHERE a.user_id=:u AND a.school_id IS NULL AND a.active AND r.code=:c AND r.level='PLATFORM' FOR UPDATE OF a"""), params).first()

    def update_rbac_assignments_3(self, params):
        return self.connection.execute(text("UPDATE rbac_assignments SET active=false, reason=:r, version=version+1, updated_at=now() WHERE id=:id"), params)

    def select_platform_account_status(self, params):
        return self.connection.execute(text("SELECT status FROM platform_account_status WHERE user_id=:u FOR UPDATE"), params).scalar_one_or_none()

    def select_rbac_assignments_9(self, params):
        return self.connection.execute(text("""SELECT 1 FROM rbac_assignments a JOIN rbac_roles r ON r.id=a.role_id
                WHERE a.user_id=:u AND a.school_id IS NULL AND a.active AND r.code=:m"""), params).first()

    def insert_platform_account_status_2(self, params):
        return self.connection.execute(text("""INSERT INTO platform_account_status(user_id,status,reason,changed_by_user_id) VALUES(:u,:s,:r,:by)
            ON CONFLICT (user_id) DO UPDATE SET status=EXCLUDED.status, reason=EXCLUDED.reason, changed_by_user_id=EXCLUDED.changed_by_user_id,
              changed_at=now(), version=platform_account_status.version+1"""), params)

    def update_user_device_sessions_2(self, params):
        return self.connection.execute(text("""UPDATE user_device_sessions SET revoked_at=coalesce(revoked_at,now()),revoked_reason='PLATFORM_ADMIN_REVOKED'
            WHERE id=:s AND user_id=:u AND school_id IS NULL AND revoked_at IS NULL"""), params).rowcount

    def update_users_3(self, params):
        return self.connection.execute(text("UPDATE users SET password_hash=:p, version=version+1, must_change_password=true, password_set_by='PLATFORM' WHERE id=:u"), params)

    def update_user_device_sessions_3(self, params):
        return self.connection.execute(text("""UPDATE user_device_sessions SET revoked_at=coalesce(revoked_at,now()),revoked_reason='PASSWORD_RESET'
            WHERE user_id=:u AND revoked_at IS NULL"""), params).rowcount

    def update_user_device_sessions_4(self, params):
        return self.connection.execute(text("""UPDATE user_device_sessions SET revoked_at=coalesce(revoked_at,now()),revoked_reason='PASSWORD_RESET'
                WHERE user_id=:u AND revoked_at IS NULL"""), params).rowcount

    def select_users_8(self, params):
        return self.connection.execute(text("SELECT full_name FROM users WHERE id=:u"), params).scalar_one()
