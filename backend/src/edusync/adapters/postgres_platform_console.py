"""SQL of router.py, moved out of the route (architecture of 20/12/2026)."""
from __future__ import annotations

from sqlalchemy import text



class PostgresPlatformConsoleDesk:
    def __init__(self, connection):
        self.connection = connection

    def count_audit_events(self):
        return self.connection.execute(text("SELECT count(*) FROM audit_events")).scalar_one()

    def count_outbox_events(self):
        return self.connection.execute(text("SELECT count(*) FROM outbox_events WHERE published_at IS NULL")).scalar_one()

    def select_schools(self, params, *, cols):
        return self.connection.execute(text("SELECT status, version, " + ", ".join(cols) + " FROM schools WHERE id=:id FOR UPDATE"), params).mappings().first()

    def update_schools(self, params, *, cols):
        return self.connection.execute(text("UPDATE schools SET " + ", ".join(f"{k}=:{k}" for k in cols) + ", updated_at=now(), version=version+1 WHERE id=:id AND version=:v RETURNING version"), params).first()

    def select_school_memberships(self, params):
        return self.connection.execute(text("""SELECT u.id, u.email, u.full_name, u.active FROM school_memberships m JOIN users u ON u.id=m.user_id
            JOIN rbac_assignments a ON a.membership_id=m.id AND a.active JOIN rbac_roles r ON r.id=a.role_id AND r.code=:admin
            WHERE m.id=:mid AND m.school_id=:sid AND m.active FOR UPDATE OF u"""), params).mappings().first()

    def count_school_memberships(self, params):
        return self.connection.execute(text("SELECT count(*) FROM school_memberships WHERE user_id=:u AND active AND school_id<>:sid"), params).scalar_one()

    def select_rbac_assignments(self, params):
        return self.connection.execute(text("SELECT 1 FROM rbac_assignments WHERE user_id=:u AND school_id IS NULL AND active"), params).first()

    def update_users(self, params):
        return self.connection.execute(text("UPDATE users SET password_hash=:p, must_change_password=false, version=version+1 WHERE id=:u"), params)

    def update_users_2(self, params):
        return self.connection.execute(text("UPDATE users SET password_hash=:p, must_change_password=true, password_set_by='PLATFORM', version=version+1 WHERE id=:u"), params)

    def update_user_device_sessions(self, params):
        return self.connection.execute(text("""UPDATE user_device_sessions SET revoked_at=coalesce(revoked_at,now()), revoked_reason=coalesce(revoked_reason,'ACCESS_RESET')
            WHERE user_id=:u AND revoked_at IS NULL"""), params).rowcount

    def count_users(self, params, *, filters):
        return self.connection.execute(text("SELECT count(*) FROM users u WHERE "+filters), params).scalar_one()

    def select_users(self, params, *, filters):
        return self.connection.execute(text("""SELECT u.id,u.full_name,u.email,u.active,u.is_platform_admin,u.created_at,
          count(DISTINCT m.id) FILTER(WHERE m.active=true) school_memberships,
          bool_or(pr.code='COLLABORATEUR_PLATEFORME' AND pa.active=true) collaborator_platform,
          string_agg(DISTINCT s.code,', ' ORDER BY s.code) FILTER(WHERE m.active=true) schools
          FROM users u LEFT JOIN school_memberships m ON m.user_id=u.id LEFT JOIN schools s ON s.id=m.school_id
          LEFT JOIN rbac_assignments pa ON pa.user_id=u.id AND pa.school_id IS NULL LEFT JOIN rbac_roles pr ON pr.id=pa.role_id
          WHERE """+filters+"""
          GROUP BY u.id ORDER BY lower(u.full_name),u.id LIMIT :lim OFFSET :off"""), params).mappings().all()

    def select_audit_events(self, params):
        return self.connection.execute(text("""SELECT a.id,a.occurred_at,a.school_id,s.code school_code,a.actor_user_id,u.full_name actor,a.action,a.entity_type,a.entity_id,a.source,a.result,a.reason
        FROM audit_events a LEFT JOIN schools s ON s.id=a.school_id LEFT JOIN users u ON u.id=a.actor_user_id
        WHERE (CAST(:ca AS timestamptz) IS NULL OR (a.occurred_at,a.id)<(:ca,:cid)) ORDER BY a.occurred_at DESC,a.id DESC LIMIT :lim"""), params).mappings().all()

    def select_platform_diagnostics(self):
        return self.connection.execute(text('SELECT 1')).scalar_one()

    def count_outbox_events_2(self):
        return self.connection.execute(text('SELECT count(*) FROM outbox_events WHERE published_at IS NULL')).scalar_one()

    def count_sync_conflicts(self):
        return self.connection.execute(text("SELECT count(*) FROM sync_conflicts WHERE status IN ('CONFLICT','REJECTED')")).scalar_one()

    def count_schools(self):
        return self.connection.execute(text("SELECT count(*) FROM schools WHERE status='ACTIVE'")).scalar_one()

    def count_user_device_sessions(self):
        return self.connection.execute(text("SELECT count(*) FROM user_device_sessions WHERE revoked_at IS NULL")).scalar_one()

    def count_communication_deliveries(self):
        return self.connection.execute(text("SELECT count(*) FROM communication_deliveries WHERE status='FAILED' AND attempts>=5")).scalar_one()

    def select_platform_system_notifications(self, params):
        return self.connection.execute(text("""SELECT n.id,n.title,n.body,n.severity,n.target_scope,n.target_school_id,s.code target_school_code,
          n.recipient_count,n.created_at,u.full_name created_by
          FROM platform_system_notifications n LEFT JOIN schools s ON s.id=n.target_school_id LEFT JOIN users u ON u.id=n.created_by
          ORDER BY n.created_at DESC,n.id DESC LIMIT :lim OFFSET :off"""), params).mappings().all()

    def select_schools_2(self, params):
        return self.connection.execute(text("SELECT id,status FROM schools WHERE id=:sid"), params).mappings().first()

    def select_school_memberships_2(self, params):
        return self.connection.execute(text("""SELECT DISTINCT m.school_id,m.user_id FROM school_memberships m JOIN schools s ON s.id=m.school_id JOIN users u ON u.id=m.user_id
             WHERE m.active=true AND u.active=true AND s.status='ACTIVE'
             AND (:scope='ALL_ACTIVE_SCHOOLS' OR m.school_id=:sid)"""), params).mappings().all()

    def insert_platform_system_notifications(self, params):
        return self.connection.execute(text("""INSERT INTO platform_system_notifications(id,title,body,severity,target_scope,target_school_id,created_by,recipient_count)
             VALUES(:id,:title,:body,:sev,:scope,:sid,:uid,:count)"""), params)

    def insert_notifications(self, params):
        return self.connection.execute(text("""INSERT INTO notifications(school_id,user_id,category,title,body) VALUES(:sid,:uid,:cat,:title,:body)"""), params)

    def select_rbac_roles(self):
        return self.connection.execute(text("""SELECT r.id,r.code,r.label,r.description,r.status,count(rc.capability_code) capability_count
          FROM rbac_roles r LEFT JOIN rbac_role_capabilities rc ON rc.role_id=r.id
          WHERE r.level='SCHOOL' AND r.kind='SCHOOL_STANDARD' AND r.status='ACTIVE'
          GROUP BY r.id ORDER BY r.label""")).mappings().all()

    def select_school_memberships_3(self, params):
        return self.connection.execute(text("SELECT id,school_id,user_id,active FROM school_memberships WHERE id=:id FOR UPDATE"), params).mappings().first()

    def update_school_memberships(self, params):
        return self.connection.execute(text("UPDATE school_memberships SET active=false,version=version+1 WHERE id=:id"), params)

    def update_rbac_assignments(self, params):
        return self.connection.execute(text("UPDATE rbac_assignments SET active=false,version=version+1,updated_at=now() WHERE membership_id=:id AND active=true"), params)

    def update_user_device_sessions_2(self, params):
        return self.connection.execute(text("UPDATE user_device_sessions SET revoked_at=coalesce(revoked_at,now()) WHERE user_id=:uid AND school_id=:sid AND revoked_at IS NULL"), params)

    def select_school_memberships_4(self, params):
        return self.connection.execute(text("SELECT m.id,m.school_id,m.user_id,m.active,s.status school_status,u.active user_active FROM school_memberships m JOIN schools s ON s.id=m.school_id JOIN users u ON u.id=m.user_id WHERE m.id=:id FOR UPDATE"), params).mappings().first()

    def update_school_memberships_2(self, params):
        return self.connection.execute(text("UPDATE school_memberships SET active=true,version=version+1 WHERE id=:id"), params)

    def select_rbac_roles_2(self, params):
        return self.connection.execute(text("SELECT id,code FROM rbac_roles WHERE code=:code AND level='SCHOOL' AND kind='SCHOOL_STANDARD' AND status='ACTIVE'"), params).mappings().first()

    def select_rbac_assignments_2(self, params):
        return self.connection.execute(text("SELECT id,active FROM rbac_assignments WHERE membership_id=:mid AND role_id=:rid ORDER BY created_at DESC LIMIT 1 FOR UPDATE"), params).mappings().first()

    def update_rbac_assignments_2(self, params):
        return self.connection.execute(text("UPDATE rbac_assignments SET active=true,reason=:reason,valid_until=NULL,version=version+1,updated_at=now() WHERE id=:id"), params)

    def insert_rbac_assignments(self, params):
        return self.connection.execute(text("INSERT INTO rbac_assignments(user_id,role_id,school_id,membership_id,active,granted_by_user_id,reason) VALUES(:uid,:rid,:sid,:mid,true,:by,:reason) RETURNING id"), params).scalar_one()

    def insert_rbac_assignment_scopes(self, params):
        return self.connection.execute(text("""INSERT INTO rbac_assignment_scopes(assignment_id,scope_type,scope_value)
          SELECT :id,'SCHOOL',NULL WHERE NOT EXISTS
          (SELECT 1 FROM rbac_assignment_scopes WHERE assignment_id=:id)"""), params)

    def select_rbac_assignments_3(self, params):
        return self.connection.execute(text("""SELECT a.id,a.active FROM rbac_assignments a JOIN rbac_roles r ON r.id=a.role_id
          WHERE a.membership_id=:mid AND r.code=:code AND r.level='SCHOOL' AND r.kind='SCHOOL_STANDARD' ORDER BY a.created_at DESC LIMIT 1 FOR UPDATE"""), params).mappings().first()

    def update_rbac_assignments_3(self, params):
        return self.connection.execute(text("UPDATE rbac_assignments SET active=false,version=version+1,updated_at=now(),reason=:reason WHERE id=:id"), params)

    def select_users_2(self, params):
        return self.connection.execute(text("SELECT id,active FROM users WHERE id=:uid FOR UPDATE"), params).mappings().first()

    def select_rbac_roles_3(self):
        return self.connection.execute(text("SELECT id FROM rbac_roles WHERE code='COLLABORATEUR_PLATEFORME' AND kind='PLATFORM_STANDARD' AND status='ACTIVE'")).scalar_one_or_none()

    def select_rbac_assignments_4(self, params):
        return self.connection.execute(text("SELECT id,active FROM rbac_assignments WHERE user_id=:uid AND role_id=:rid AND school_id IS NULL ORDER BY created_at DESC LIMIT 1 FOR UPDATE"), params).mappings().first()

    def update_rbac_assignments_4(self, params):
        return self.connection.execute(text("UPDATE rbac_assignments SET active=true,valid_from=now(),valid_until=NULL,granted_by_user_id=:by,reason=:reason,version=version+1,updated_at=now() WHERE id=:id"), params)

    def insert_rbac_assignments_2(self, params):
        return self.connection.execute(text("INSERT INTO rbac_assignments(user_id,role_id,granted_by_user_id,reason) VALUES(:uid,:rid,:by,:reason) RETURNING id"), params).scalar_one()

    def insert_rbac_assignment_scopes_2(self, params):
        return self.connection.execute(text("INSERT INTO rbac_assignment_scopes(assignment_id,scope_type,scope_value) VALUES(:id,'PLATFORM',NULL)"), params)

    def update_users_3(self, params):
        return self.connection.execute(text("UPDATE users SET is_platform_admin=true,version=version+1 WHERE id=:uid"), params)

    def select_rbac_assignments_5(self, params):
        return self.connection.execute(text("SELECT a.id FROM rbac_assignments a JOIN rbac_roles r ON r.id=a.role_id WHERE a.user_id=:uid AND a.school_id IS NULL AND a.active=true AND r.code='COLLABORATEUR_PLATEFORME' FOR UPDATE"), params).mappings().first()

    def update_rbac_assignments_5(self, params):
        return self.connection.execute(text("UPDATE rbac_assignments SET active=false,reason=:reason,version=version+1,updated_at=now() WHERE id=:id"), params)

    def select_rbac_assignments_6(self, params):
        return self.connection.execute(text("SELECT 1 FROM rbac_assignments a JOIN rbac_roles r ON r.id=a.role_id WHERE a.user_id=:uid AND a.school_id IS NULL AND a.active=true AND r.level='PLATFORM' AND r.status='ACTIVE' LIMIT 1"), params).first()

    def update_users_4(self, params):
        return self.connection.execute(text("UPDATE users SET is_platform_admin=false,version=version+1 WHERE id=:uid"), params)

    def update_user_device_sessions_3(self, params):
        return self.connection.execute(text("UPDATE user_device_sessions SET revoked_at=coalesce(revoked_at,now()),revoked_reason=coalesce(revoked_reason,'PLATFORM_ROLE_REVOKED') WHERE user_id=:uid AND school_id IS NULL AND organisation_id IS NULL AND revoked_at IS NULL"), params)

    def end_school_sessions(self, params):
        """Real effect of a suspension: every open session of the school ends now."""
        self.connection.execute(text("""UPDATE user_device_sessions SET revoked_at=coalesce(revoked_at,now()),
                    revoked_reason=coalesce(revoked_reason,'SCHOOL_SUSPENDED') WHERE school_id=:s AND revoked_at IS NULL"""), params)

    def invitation_sets_password(self, params):
        """The person chooses the password through the link: the random bootstrap secret is never shown."""
        self.connection.execute(text("UPDATE users SET must_change_password=false WHERE id=:u"), params)
