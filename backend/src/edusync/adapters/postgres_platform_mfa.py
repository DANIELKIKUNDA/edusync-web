"""SQL of platform_mfa.py, moved out of the route (architecture of 20/12/2026)."""
from __future__ import annotations

from sqlalchemy import text



class PostgresPlatformMfaDesk:
    def __init__(self, connection):
        self.connection = connection

    def security_audit(self, params):
        return self.connection.execute(text("""INSERT INTO audit_events(school_id,actor_user_id,action,entity_type,entity_id,source,result,reason,new_json)
        VALUES(NULL,:actor,:a,'UserSecurity',:uid,'WEB',:res,:reason,CAST(:d AS jsonb))"""), params)

    def active_factor(self, params, *, lock):
        sql = "SELECT id, secret_ciphertext, last_used_step, confirmed_at FROM user_mfa_factors WHERE user_id=:u AND status='ACTIVE'"
        return self.connection.execute(text(sql + (" FOR UPDATE" if lock else "")), params).mappings().first()

    def is_platform_member(self, params):
        return self.connection.execute(text("""SELECT 1 FROM rbac_assignments a JOIN rbac_roles r ON r.id=a.role_id
        WHERE a.user_id=:u AND a.school_id IS NULL AND a.active AND r.level='PLATFORM' AND r.status='ACTIVE'
          AND a.valid_from<=now() AND (a.valid_until IS NULL OR a.valid_until>now()) LIMIT 1"""), params).first()

    def consume_challenges(self, params):
        return self.connection.execute(text("UPDATE mfa_challenges SET consumed_at=now() WHERE user_id=:u AND consumed_at IS NULL"), params)

    def create_challenge(self, params):
        return self.connection.execute(text("""INSERT INTO mfa_challenges(user_id,purpose,token_hash,user_version,expires_at,scope,school_id,membership_id)
        VALUES(:u,:p,:h,:v,now()+make_interval(secs=>:s),:scope,:sid,:mid)"""), params)

    def challenge(self, params):
        return self.connection.execute(text("""SELECT c.id, c.user_id, c.purpose, c.attempts, c.scope, c.school_id, c.membership_id
        FROM mfa_challenges c JOIN users u ON u.id=c.user_id
        WHERE c.token_hash=:h AND c.purpose=:p AND c.consumed_at IS NULL AND c.expires_at>now() AND c.attempts<:max
          AND u.active AND u.version=c.user_version FOR UPDATE OF c"""), params).mappings().first()

    def challenge_state(self, params):
        return self.connection.execute(text("""SELECT c.purpose, c.consumed_at IS NOT NULL AS consumed, c.expires_at<=now() AS expired, c.attempts,
        (u.active AND u.version=c.user_version) AS account_ok FROM mfa_challenges c JOIN users u ON u.id=c.user_id WHERE c.token_hash=:h"""), params).mappings().first()

    def count_attempt(self, params):
        return self.connection.execute(text("UPDATE mfa_challenges SET attempts=attempts+1 WHERE id=:id RETURNING attempts"), params).scalar_one()

    def consume_challenge(self, params):
        return self.connection.execute(text("UPDATE mfa_challenges SET consumed_at=now() WHERE id=:id"), params)

    def revoke_pending_factors(self, params):
        return self.connection.execute(text("""UPDATE user_mfa_factors SET status='REVOKED', revoked_at=now(), revoked_reason='ENROLMENT_RESTARTED'
        WHERE user_id=:u AND status='PENDING'"""), params)

    def create_factor(self, params):
        return self.connection.execute(text("INSERT INTO user_mfa_factors(user_id,status,secret_ciphertext) VALUES(:u,'PENDING',:c)"), params)

    def revoke_recovery_codes(self, params):
        return self.connection.execute(text("UPDATE user_mfa_recovery_codes SET revoked_at=now() WHERE user_id=:u AND used_at IS NULL AND revoked_at IS NULL"), params)

    def add_recovery_code(self, params):
        return self.connection.execute(text("INSERT INTO user_mfa_recovery_codes(user_id,factor_id,code_hash) VALUES(:u,:f,:h)"), params)

    def locked_pending_factor(self, params):
        return self.connection.execute(text("SELECT id, secret_ciphertext FROM user_mfa_factors WHERE user_id=:u AND status='PENDING' FOR UPDATE"), params).mappings().first()

    def activate_factor(self, params):
        return self.connection.execute(text("""UPDATE user_mfa_factors SET status='ACTIVE', confirmed_at=now(), last_used_step=:s WHERE id=:id"""), params)

    def advance_step(self, params):
        return self.connection.execute(text("UPDATE user_mfa_factors SET last_used_step=:s WHERE id=:id AND last_used_step<:s"), params).rowcount

    def unused_recovery_codes(self, params):
        return self.connection.execute(text("""SELECT id, code_hash FROM user_mfa_recovery_codes WHERE user_id=:u AND used_at IS NULL AND revoked_at IS NULL
        ORDER BY created_at FOR UPDATE"""), params).mappings().all()

    def use_recovery_code(self, params):
        return self.connection.execute(text("UPDATE user_mfa_recovery_codes SET used_at=now() WHERE id=:id AND used_at IS NULL"), params).rowcount

    def recovery_code_count(self, params):
        return self.connection.execute(text("""SELECT count(*) FROM user_mfa_recovery_codes WHERE user_id=:u AND used_at IS NULL AND revoked_at IS NULL"""), params).scalar_one()

    def revoke_factors(self, params):
        return self.connection.execute(text("""UPDATE user_mfa_factors SET status='REVOKED', revoked_at=now(), revoked_reason=:r
        WHERE user_id=:u AND status IN ('ACTIVE','PENDING')"""), params).rowcount

    def revoke_all_recovery_codes(self, params):
        return self.connection.execute(text("UPDATE user_mfa_recovery_codes SET revoked_at=now() WHERE user_id=:u AND used_at IS NULL AND revoked_at IS NULL"), params).rowcount

    def mark_stepup(self, params):
        return self.connection.execute(text("UPDATE user_device_sessions SET mfa_stepup_at=now() WHERE id=:id"), params)

    def recent_stepup(self, params):
        return self.connection.execute(text("""SELECT 1 FROM user_device_sessions WHERE id=:id AND revoked_at IS NULL
        AND mfa_stepup_at IS NOT NULL AND mfa_stepup_at > now()-make_interval(secs=>:s)"""), params).first()

    def security_notification(self, params):
        return self.connection.execute(text("""INSERT INTO notifications(school_id,user_id,category,severity,title,body,link_path)
        VALUES(NULL,:u,'SECURITY','WARNING',:t,:b,NULL)"""), params)
