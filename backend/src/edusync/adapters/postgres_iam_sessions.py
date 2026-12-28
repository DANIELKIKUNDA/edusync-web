"""SQL of router.py, moved out of the route (architecture of 20/12/2026)."""
from __future__ import annotations

from sqlalchemy import text



class PostgresIamSessionDesk:
    def __init__(self, connection):
        self.connection = connection

    def create_device_session(self, params):
        return self.connection.execute(text("""INSERT INTO user_device_sessions(user_id,school_id,organisation_id,membership_id,token_hash,label,user_agent_hash,user_version,membership_version,expires_at,mfa_verified_at,mfa_method,mfa_stepup_at,mfa_required)
        VALUES(:uid,:sid,:oid,:mid,:th,:label,:uah,:uv,:mv,CASE WHEN :days>0 THEN now()+make_interval(days=>:days) END,
               coalesce(CAST(:mva AS timestamptz), CASE WHEN CAST(:mfa AS text) IS NOT NULL THEN now() END),:mfa,
               CASE WHEN CAST(:mva AS timestamptz) IS NULL AND CAST(:mfa AS text) IS NOT NULL THEN now() END,:req) RETURNING id,expires_at"""), params).one()

    def revoke_replaced_sessions(self, params):
        return self.connection.execute(text("""UPDATE user_device_sessions SET revoked_at=now(), revoked_reason='REPLACED_IN_BROWSER'
            WHERE user_id=:u AND revoked_at IS NULL AND token_hash=:th"""), params)

    def school_currency(self, params):
        return self.connection.execute(text("""SELECT default_currency FROM fee_types WHERE school_id=:s AND enabled
                ORDER BY (upper(code) LIKE 'MINERVAL%') DESC, (periodicity='MONTHLY') DESC, code LIMIT 1"""), params).first()

    def my_schools(self, params):
        return self.connection.execute(text("""SELECT s.code, s.name FROM school_memberships m JOIN schools s ON s.id=m.school_id
        WHERE m.user_id=:u AND m.active AND s.status='ACTIVE' ORDER BY s.name"""), params).mappings().all()

    def is_platform_member(self, params):
        return self.connection.execute(text("""SELECT 1 FROM rbac_assignments a JOIN rbac_roles r ON r.id=a.role_id
        WHERE a.user_id=:u AND a.school_id IS NULL AND a.active AND r.level='PLATFORM' AND r.status='ACTIVE'
          AND a.valid_from<=now() AND (a.valid_until IS NULL OR a.valid_until>now()) LIMIT 1"""), params).first()

    def must_change_password(self, params):
        return self.connection.execute(text("SELECT must_change_password FROM users WHERE id=:u"), params).scalar()

    def set_own_password(self, params):
        return self.connection.execute(text("""UPDATE users SET password_hash=:p, version=version+1, must_change_password=false, password_set_by='SELF'
            WHERE id=:u AND version=:v"""), params)

    def security_audit(self, params):
        return self.connection.execute(text("""INSERT INTO audit_events(school_id,actor_user_id,action,entity_type,entity_id,source,new_json)
        VALUES(:sid,:uid,:a,'UserSecurity',:uid,'WEB',CAST(:d AS jsonb))"""), params)

    def change_password_versioned(self, params):
        return self.connection.execute(text("UPDATE users SET password_hash=:password_hash, version=version+1 WHERE id=:user_id AND version=:version"), params)

    def revoke_sessions_password_changed(self, params):
        return self.connection.execute(text("UPDATE user_device_sessions SET revoked_at=coalesce(revoked_at,now()),revoked_reason='PASSWORD_CHANGED' WHERE user_id=:uid AND revoked_at IS NULL"), params).rowcount

    def revoke_push_password_changed(self, params):
        return self.connection.execute(text("UPDATE push_subscriptions SET revoked_at=now(),revoked_reason='PASSWORD_CHANGED' WHERE user_id=:uid AND revoked_at IS NULL"), params)

    def user_for_reset(self, params):
        return self.connection.execute(text("""SELECT u.id, u.email, u.full_name FROM users u WHERE lower(u.email::text)=:e AND u.active
            AND (EXISTS (SELECT 1 FROM school_memberships m JOIN schools s ON s.id=m.school_id WHERE m.user_id=u.id AND m.active AND s.status='ACTIVE')
              OR EXISTS (SELECT 1 FROM organisation_members m JOIN organisations o ON o.id=m.organisation_id
                          WHERE m.user_id=u.id AND m.withdrawn_at IS NULL AND o.status='ACTIVE'))
            AND NOT EXISTS (SELECT 1 FROM rbac_assignments a JOIN rbac_roles r ON r.id=a.role_id WHERE a.user_id=u.id AND r.kind LIKE 'PLATFORM%' AND a.active)
            AND NOT u.is_platform_admin"""), params).mappings().first()

    def platform_member_for_help(self, params):
        return self.connection.execute(text("""SELECT u.id FROM users u WHERE lower(u.email::text)=:e AND u.active
            AND (u.is_platform_admin OR EXISTS (SELECT 1 FROM rbac_assignments a JOIN rbac_roles r ON r.id=a.role_id
                                                 WHERE a.user_id=u.id AND r.kind LIKE 'PLATFORM%' AND a.active))"""), params).scalar()

    def set_password_after_reset(self, params):
        return self.connection.execute(text("""UPDATE users SET password_hash=:p, version=version+1, must_change_password=false, password_set_by='SELF' WHERE id=:u"""), params)

    def revoke_sessions_after_reset(self, params):
        return self.connection.execute(text("""UPDATE user_device_sessions SET revoked_at=coalesce(revoked_at,now()), revoked_reason='PASSWORD_RESET'
            WHERE user_id=:u AND revoked_at IS NULL"""), params).rowcount

    def revoke_push_after_reset(self, params):
        return self.connection.execute(text("UPDATE push_subscriptions SET revoked_at=now(), revoked_reason='PASSWORD_RESET' WHERE user_id=:u AND revoked_at IS NULL"), params)

    def is_platform_member_any(self, params):
        return self.connection.execute(text("""SELECT 1 FROM rbac_assignments a JOIN rbac_roles r ON r.id=a.role_id
        WHERE a.user_id=:u AND a.school_id IS NULL AND a.active AND r.level='PLATFORM' LIMIT 1"""), params).first()

    def set_first_password(self, params):
        return self.connection.execute(text("""UPDATE users SET password_hash=:p, version=version+1, must_change_password=false, password_set_by='SELF' WHERE id=:u"""), params)

    def user_email(self, params):
        return self.connection.execute(text("SELECT email::text FROM users WHERE id=:u"), params).scalar_one()

    def expire_idle_session(self, params):
        return self.connection.execute(text("""UPDATE user_device_sessions SET revoked_at=now(),revoked_reason=CASE
              WHEN expires_at<=now() THEN 'ABSOLUTE_EXPIRY' ELSE 'IDLE_TIMEOUT' END
            WHERE revoked_at IS NULL AND (
              -- Optional owner policies (disabled by default: no periodic re-authentication). A late request carrying
              -- the preceding token is NOT a revocation signal: Chrome/PWA can freeze an in-flight request during sleep
              -- and resume it after the rotation grace period. Revoking here turned a normal wake-up into a logout.
              token_hash=:th AND (expires_at<=now() OR (:idle>0 AND last_seen_at<=now()-make_interval(days=>:idle))))
            RETURNING id"""), params).first()

    def live_session(self, params):
        return self.connection.execute(text("""SELECT s.*,u.active,u.version current_user_version,u.is_platform_admin
            FROM user_device_sessions s JOIN users u ON u.id=s.user_id
            WHERE s.revoked_at IS NULL AND (s.expires_at IS NULL OR s.expires_at>now()) AND (s.token_hash=:th OR (s.previous_token_hash=:th AND s.previous_valid_until>now())) FOR UPDATE OF s"""), params).mappings().first()

    def replayed_token(self, params):
        return self.connection.execute(text("""SELECT 1 FROM user_device_sessions WHERE revoked_at IS NULL
                AND previous_token_hash=:th AND previous_valid_until<=now() LIMIT 1"""), params).first()

    def membership_state(self, params):
        return self.connection.execute(text("SELECT active,version FROM school_memberships WHERE id=:id AND user_id=:uid AND school_id=:sid"), params).mappings().first()

    def school_status(self, params):
        return self.connection.execute(text("SELECT status FROM schools WHERE id=:sid"), params).scalar_one_or_none()

    def is_platform_admin_role(self, params):
        return self.connection.execute(text("SELECT 1 FROM rbac_assignments a JOIN rbac_roles r ON r.id=a.role_id WHERE a.user_id=:uid AND a.school_id IS NULL AND a.active=true AND r.level='PLATFORM' AND r.status='ACTIVE' AND a.valid_from<=now() AND (a.valid_until IS NULL OR a.valid_until>now()) LIMIT 1"), params).first()

    def touch_session(self, params):
        return self.connection.execute(text("UPDATE user_device_sessions SET last_seen_at=now() WHERE id=:id"), params)

    def session_user(self, params):
        return self.connection.execute(text("SELECT id,email,full_name FROM users WHERE id=:id"), params).mappings().one()

    def session_school(self, params):
        return self.connection.execute(text("SELECT id,code,name FROM schools WHERE id=:id"), params).mappings().one()

    def logout_session(self, params):
        return self.connection.execute(text("UPDATE user_device_sessions SET revoked_at=coalesce(revoked_at,now()),revoked_reason=coalesce(revoked_reason,'USER_LOGOUT') WHERE token_hash=:th OR previous_token_hash=:th"), params)

    def my_sessions(self, params):
        return self.connection.execute(text("SELECT id,label,created_at,last_seen_at,revoked_at FROM user_device_sessions WHERE user_id=:uid AND school_id=:sid ORDER BY last_seen_at DESC"), params).mappings()

    def revoke_my_session(self, params):
        return self.connection.execute(text("UPDATE user_device_sessions SET revoked_at=coalesce(revoked_at,now()),revoked_reason='USER_REVOKED' WHERE id=:id AND user_id=:uid AND school_id=:sid"), params)

    def session_owner(self, params):
        return self.connection.execute(text("SELECT user_id FROM user_device_sessions WHERE revoked_at IS NULL AND (token_hash=:th OR previous_token_hash=:th)"), params).scalar_one_or_none()

    def revoke_all_sessions(self, params):
        return self.connection.execute(text("UPDATE user_device_sessions SET revoked_at=now(),revoked_reason='USER_LOGOUT_ALL' WHERE user_id=:u AND revoked_at IS NULL"), params).rowcount

    def revoke_all_push(self, params):
        return self.connection.execute(text("UPDATE push_subscriptions SET revoked_at=now(),revoked_reason='USER_LOGOUT_ALL' WHERE user_id=:u AND revoked_at IS NULL"), params)

    def my_devices(self, params):
        return self.connection.execute(text("""SELECT s.id,s.label,s.created_at,s.last_seen_at,s.revoked_at,(s.token_hash=:th OR s.previous_token_hash=:th) AS current,
              coalesce(sc.name,o.name,'Plateforme EduSync') AS context
            FROM user_device_sessions s LEFT JOIN schools sc ON sc.id=s.school_id LEFT JOIN organisations o ON o.id=s.organisation_id
            WHERE s.user_id=:u AND s.revoked_at IS NULL ORDER BY s.last_seen_at DESC LIMIT 100"""), params).mappings()

    def revoke_device(self, params):
        return self.connection.execute(text("UPDATE user_device_sessions SET revoked_at=coalesce(revoked_at,now()),revoked_reason='USER_REVOKED' WHERE id=:id AND user_id=:u AND revoked_at IS NULL"), params).rowcount

    def avatar(self, params):
        return self.connection.execute(text("SELECT object_key, content_type, sha256 FROM user_avatars WHERE user_id=:u"), params).mappings().first()

    def save_avatar(self, params):
        return self.connection.execute(text("""INSERT INTO user_avatars(user_id,object_key,content_type,sha256,byte_size) VALUES(:u,:k,'image/webp',:h,:n)
            ON CONFLICT(user_id) DO UPDATE SET object_key=EXCLUDED.object_key,sha256=EXCLUDED.sha256,byte_size=EXCLUDED.byte_size,
            updated_at=now(),version=user_avatars.version+1"""), params)

    def delete_avatar(self, params):
        return self.connection.execute(text("DELETE FROM user_avatars WHERE user_id=:u RETURNING object_key"), params).first()

    def avatar_hash(self, params):
        return self.connection.execute(text("SELECT sha256 FROM user_avatars WHERE user_id=:u"), params).scalar()

    def platform_session(self, params, *, lock):
        return self.connection.execute(text("""SELECT s.*, u.active, u.version current_user_version FROM user_device_sessions s JOIN users u ON u.id=s.user_id
        WHERE s.revoked_at IS NULL AND (s.expires_at IS NULL OR s.expires_at>now())
          AND (s.token_hash=:th OR (s.previous_token_hash=:th AND s.previous_valid_until>now()))""" + (" FOR UPDATE OF s" if lock else "")), params).mappings().first()

    def platform_role_labels(self, params):
        return self.connection.execute(text("""SELECT DISTINCT r.label FROM rbac_assignments a JOIN rbac_roles r ON r.id=a.role_id
        WHERE a.user_id=:u AND a.school_id IS NULL AND a.active AND r.level='PLATFORM' AND r.status='ACTIVE'
          AND a.valid_from<=now() AND (a.valid_until IS NULL OR a.valid_until>now()) ORDER BY 1"""), params)

    def school_role_labels(self, params):
        return self.connection.execute(text("""SELECT s.code, r.label FROM school_memberships m JOIN schools s ON s.id=m.school_id
          JOIN rbac_assignments a ON a.user_id=m.user_id AND a.school_id=s.id AND a.active
            AND a.valid_from<=now() AND (a.valid_until IS NULL OR a.valid_until>now())
          JOIN rbac_roles r ON r.id=a.role_id AND r.status='ACTIVE'
        WHERE m.user_id=:u AND m.active AND s.status='ACTIVE' GROUP BY s.code, r.label ORDER BY 1, 2"""), params)

    def school_code(self, params):
        return self.connection.execute(text("SELECT code FROM schools WHERE id=:s"), params).scalar()

    def end_session_for_switch(self, params):
        return self.connection.execute(text("UPDATE user_device_sessions SET revoked_at=now(), revoked_reason='CONTEXT_SWITCH' WHERE id=:id"), params)
