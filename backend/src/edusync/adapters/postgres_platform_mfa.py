"""The second factor on PostgreSQL (the platform/IAM role is the only one that reads these tables) and its TOTP device."""
from __future__ import annotations

import json

from sqlalchemy import text

from edusync.modules.iam.application.platform_mfa import SecondFactor
from edusync.modules.iam.domain.second_factor import Challenge, FactorRules, MfaSecretUnreadable
from edusync.shared.infrastructure import mfa

_LIVE_CODES = "user_id=:u AND used_at IS NULL AND revoked_at IS NULL"


def _s(value):
    return str(value) if value else None


class PostgresFactorBook:
    def __init__(self, connection):
        self.connection = connection

    def _run(self, sql, **params):
        return self.connection.execute(text(sql), params)

    def active(self, user_id, *, lock=False):
        return self._run("SELECT id, secret_ciphertext, last_used_step, confirmed_at FROM user_mfa_factors WHERE user_id=:u AND status='ACTIVE'"
                         + (" FOR UPDATE" if lock else ""), u=str(user_id)).mappings().first()

    def platform_member(self, user_id):
        return self._run("""SELECT 1 FROM rbac_assignments a JOIN rbac_roles r ON r.id=a.role_id
        WHERE a.user_id=:u AND a.school_id IS NULL AND a.active AND r.level='PLATFORM' AND r.status='ACTIVE'
          AND a.valid_from<=now() AND (a.valid_until IS NULL OR a.valid_until>now()) LIMIT 1""", u=str(user_id)).first() is not None

    def trace(self, *, user_id, actor_user_id, action, rejected, reason, detail):
        self._run("""INSERT INTO audit_events(school_id,actor_user_id,action,entity_type,entity_id,source,result,reason,new_json)
        VALUES(NULL,:actor,:a,'UserSecurity',:uid,'WEB',:res,:reason,CAST(:d AS jsonb))""", actor=str(actor_user_id), uid=str(user_id), a=action,
                  res="REJECTED" if rejected else "SUCCESS", reason=reason, d=json.dumps(detail))

    def end_challenges(self, user_id):
        self._run("UPDATE mfa_challenges SET consumed_at=now() WHERE user_id=:u AND consumed_at IS NULL", u=str(user_id))

    def open_challenge(self, *, user_id, purpose, digest, user_version, seconds, scope, school_id, membership_id, organisation_id):
        self._run("""INSERT INTO mfa_challenges(user_id,purpose,token_hash,user_version,expires_at,scope,school_id,membership_id,organisation_id)
        VALUES(:u,:p,:h,:v,now()+make_interval(secs=>:s),:scope,:sid,:mid,:oid)""", u=str(user_id), p=purpose, h=digest, v=user_version, s=seconds, scope=scope,
                  sid=_s(school_id), mid=_s(membership_id), oid=_s(organisation_id))

    def usable_challenge(self, digest, purpose, max_attempts):
        row = self._run("""SELECT c.id, c.user_id, c.purpose, c.attempts, c.scope, c.school_id, c.membership_id, c.organisation_id
        FROM mfa_challenges c JOIN users u ON u.id=c.user_id
        WHERE c.token_hash=:h AND c.purpose=:p AND c.consumed_at IS NULL AND c.expires_at>now() AND c.attempts<:max
          AND u.active AND u.version=c.user_version FOR UPDATE OF c""", h=digest, p=purpose, max=max_attempts).mappings().first()
        return Challenge(str(row["id"]), row["user_id"], row["purpose"], int(row["attempts"]), row["scope"], row["school_id"], row["membership_id"], row["organisation_id"]) if row else None

    def challenge_state(self, digest):
        return self._run("""SELECT c.purpose, c.consumed_at IS NOT NULL AS consumed, c.expires_at<=now() AS expired, c.attempts,
        (u.active AND u.version=c.user_version) AS account_ok FROM mfa_challenges c JOIN users u ON u.id=c.user_id WHERE c.token_hash=:h""", h=digest).mappings().first()

    def count_attempt(self, challenge_id):
        return int(self._run("UPDATE mfa_challenges SET attempts=attempts+1 WHERE id=:id RETURNING attempts", id=challenge_id).scalar_one())

    def consume_challenge(self, challenge_id):
        self._run("UPDATE mfa_challenges SET consumed_at=now() WHERE id=:id", id=challenge_id)

    def restart_enrollment(self, user_id, sealed_secret):
        self._run("""UPDATE user_mfa_factors SET status='REVOKED', revoked_at=now(), revoked_reason='ENROLMENT_RESTARTED'
        WHERE user_id=:u AND status='PENDING'""", u=str(user_id))
        self._run("INSERT INTO user_mfa_factors(user_id,status,secret_ciphertext) VALUES(:u,'PENDING',:c)", u=str(user_id), c=sealed_secret)

    def pending(self, user_id):
        return self._run("SELECT id, secret_ciphertext FROM user_mfa_factors WHERE user_id=:u AND status='PENDING' FOR UPDATE", u=str(user_id)).mappings().first()

    def activate(self, factor_id, step):
        self._run("UPDATE user_mfa_factors SET status='ACTIVE', confirmed_at=now(), last_used_step=:s WHERE id=:id", id=factor_id, s=step)

    def advance(self, factor_id, step):
        return self._run("UPDATE user_mfa_factors SET last_used_step=:s WHERE id=:id AND last_used_step<:s", id=factor_id, s=step).rowcount == 1

    def _end_codes(self, user_id):
        return self._run(f"UPDATE user_mfa_recovery_codes SET revoked_at=now() WHERE {_LIVE_CODES}", u=str(user_id)).rowcount

    def replace_recovery_codes(self, user_id, factor_id, digests):
        self._end_codes(user_id)
        for digest in digests:
            self._run("INSERT INTO user_mfa_recovery_codes(user_id,factor_id,code_hash) VALUES(:u,:f,:h)", u=str(user_id), f=str(factor_id), h=digest)

    def unused_recovery_codes(self, user_id):
        return self._run(f"SELECT id, code_hash FROM user_mfa_recovery_codes WHERE {_LIVE_CODES} ORDER BY created_at FOR UPDATE", u=str(user_id)).mappings().all()

    def use_recovery_code(self, code_id):
        return self._run("UPDATE user_mfa_recovery_codes SET used_at=now() WHERE id=:id AND used_at IS NULL", id=code_id).rowcount == 1

    def recovery_codes_left(self, user_id):
        return int(self._run(f"SELECT count(*) FROM user_mfa_recovery_codes WHERE {_LIVE_CODES}", u=str(user_id)).scalar_one())

    def remove_all(self, user_id, reason):
        factors = self._run("""UPDATE user_mfa_factors SET status='REVOKED', revoked_at=now(), revoked_reason=:r
        WHERE user_id=:u AND status IN ('ACTIVE','PENDING')""", u=str(user_id), r=reason[:64]).rowcount
        return {"factors_revoked": factors, "recovery_codes_revoked": self._end_codes(user_id)}

    def mark_step_up(self, session_id):
        self._run("UPDATE user_device_sessions SET mfa_stepup_at=now() WHERE id=:id", id=str(session_id))

    def recent_step_up(self, session_id, seconds):
        return self._run("""SELECT 1 FROM user_device_sessions WHERE id=:id AND revoked_at IS NULL
        AND mfa_stepup_at IS NOT NULL AND mfa_stepup_at > now()-make_interval(secs=>:s)""", id=str(session_id), s=int(seconds)).first() is not None

    def tell(self, user_id, title, body):
        self._run("""INSERT INTO notifications(school_id,user_id,category,severity,title,body,link_path)
        VALUES(NULL,:u,'SECURITY','WARNING',:t,:b,NULL)""", u=str(user_id), t=title[:180], b=body)


class TotpAuthenticator:
    """RFC 6238 codes; the secret is sealed for its owner (the key is only read when a secret is needed)."""
    def __init__(self, settings):
        self.settings = settings

    def _cipher(self):
        s = self.settings
        return mfa.MfaCipher(mfa.load_mfa_key(s.mfa_encryption_key, jwt_secret=s.jwt_secret, env=s.env))

    def _open(self, user_id, sealed):
        cipher = self._cipher()
        try:
            return cipher.decrypt(sealed, owner=str(user_id))
        except Exception as exc:  # InvalidTag, malformed token, wrong key: never a "wrong code"
            raise MfaSecretUnreadable() from exc

    def new_challenge(self):
        return mfa.new_challenge_token()

    def challenge_digest(self, token):
        return mfa.hash_challenge_token(token)

    def new_secret(self, user_id, account):
        secret = mfa.new_totp_secret()
        uri = mfa.provisioning_uri(secret, account)
        return self._cipher().encrypt(secret, owner=str(user_id)), {"secret": secret, "otpauth_uri": uri, "qr_svg": mfa.qr_svg(uri)}

    def match(self, user_id, sealed_secret, code, last_step):
        return mfa.match_totp(self._open(user_id, sealed_secret), code, last_used_step=last_step)

    def diagnose(self, user_id, sealed_secret, code, last_step):
        return mfa.diagnose_totp(self._open(user_id, sealed_secret), code, last_used_step=last_step)

    def new_recovery_codes(self):
        return {code: mfa.hash_recovery_code(code) for code in mfa.new_recovery_codes()}

    def recovery_matches(self, code, digest):
        return mfa.verify_recovery_code(code, digest)


def platform_mfa(connection, settings) -> SecondFactor:
    return SecondFactor(PostgresFactorBook(connection), TotpAuthenticator(settings),
                        FactorRules(bool(settings.mfa_platform_required), int(settings.mfa_challenge_seconds), int(settings.mfa_max_attempts), int(settings.mfa_stepup_seconds)))
