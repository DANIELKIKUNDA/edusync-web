"""Platform second factor (option B): persistence and rules, independent of HTTP.

Every function takes a connection of the platform/IAM role (the only role that can read the MFA tables) and runs
inside the caller's transaction. Callers record failures in a transaction that commits before they answer, so an
attempt counter or an audit row is never rolled back by the refusal itself.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from uuid import UUID


from edusync.adapters.postgres_platform_mfa import PostgresPlatformMfaDesk
from edusync.shared.infrastructure.mfa import (
    MfaCipher, diagnose_totp, hash_recovery_code, load_mfa_key, match_totp, new_challenge_token, new_recovery_codes,
    new_totp_secret, hash_challenge_token, provisioning_uri, qr_svg, verify_recovery_code,
)


class MfaSecretUnreadable(Exception):
    """The stored secret cannot be decrypted (EDUSYNC_MFA_ENCRYPTION_KEY changed or differs between processes)."""


def _decrypt(cipher: MfaCipher, ciphertext: str, user_id) -> str:
    try:
        return cipher.decrypt(ciphertext, owner=str(user_id))
    except Exception as exc:  # InvalidTag, malformed token, wrong key: never a "wrong code"
        raise MfaSecretUnreadable() from exc


@dataclass(frozen=True)
class Challenge:
    id: str
    user_id: UUID
    purpose: str
    attempts: int
    scope: str = "PLATFORM"
    school_id: UUID | None = None
    membership_id: UUID | None = None


def cipher_for(settings) -> MfaCipher:
    return MfaCipher(load_mfa_key(settings.mfa_encryption_key, jwt_secret=settings.jwt_secret, env=settings.env))


def security_audit(conn, *, user_id, action: str, actor_user_id=None, detail: dict | None = None, reason: str | None = None,
                   rejected: bool = False) -> None:
    """Security events of an account; never contains a code, a secret or a token."""
    PostgresPlatformMfaDesk(conn).security_audit({"actor": str(actor_user_id or user_id), "uid": str(user_id), "a": action, "res": "REJECTED" if rejected else "SUCCESS",
         "reason": reason, "d": json.dumps(detail or {})})


def active_factor(conn, user_id, *, lock: bool = False):
    return PostgresPlatformMfaDesk(conn).active_factor({"u": str(user_id)}, lock=lock)


def mfa_needed(conn, settings, user_id) -> bool:
    """Platform console: required by policy, or by the account itself once it has a confirmed factor."""
    return bool(settings.mfa_platform_required) or active_factor(conn, user_id) is not None


def has_platform_role(conn, user_id) -> bool:
    return PostgresPlatformMfaDesk(conn).is_platform_member({"u": str(user_id)}) is not None


def mfa_required_everywhere(conn, settings, user_id) -> bool:
    """Owner decision 2026-10-13: an account that has a second factor, or a platform role (policy on), gives the code
    in every space it opens, school spaces included. Ordinary school accounts are not concerned (option B)."""
    if active_factor(conn, user_id) is not None:
        return True
    return bool(settings.mfa_platform_required) and has_platform_role(conn, user_id)


# ---------------------------------------------------------------- intermediate challenge

def create_challenge(conn, settings, *, user_id, user_version: int, purpose: str, scope: str = "PLATFORM",
                     school_id=None, membership_id=None) -> str:
    raw, digest = new_challenge_token()
    # One live challenge per account: a new password step supersedes the previous one.
    PostgresPlatformMfaDesk(conn).consume_challenges({"u": str(user_id)})
    PostgresPlatformMfaDesk(conn).create_challenge({"u": str(user_id), "p": purpose, "h": digest, "v": int(user_version), "s": int(settings.mfa_challenge_seconds),
         "scope": scope, "sid": str(school_id) if school_id else None, "mid": str(membership_id) if membership_id else None})
    return raw


def load_challenge(conn, settings, raw: str, purpose: str) -> Challenge | None:
    """A usable challenge: right purpose, not consumed, not expired, attempts left, account unchanged and active."""
    row = PostgresPlatformMfaDesk(conn).challenge({"h": hash_challenge_token(raw), "p": purpose, "max": int(settings.mfa_max_attempts)})
    return Challenge(str(row["id"]), row["user_id"], row["purpose"], int(row["attempts"]), row["scope"], row["school_id"], row["membership_id"]) if row else None


def challenge_refusal(conn, settings, raw: str, purpose: str) -> str:
    """Why a step token is not usable, for the server log only: unknown, wrong_purpose, consumed, expired,
    attempts_exhausted, account_changed (password / version / deactivation since the password step)."""
    row = PostgresPlatformMfaDesk(conn).challenge_state({"h": hash_challenge_token(raw)})
    if row is None:
        return "unknown"
    if row["purpose"] != purpose:
        return "wrong_purpose"
    if row["consumed"]:
        return "consumed"
    if row["expired"]:
        return "expired"
    if int(row["attempts"]) >= int(settings.mfa_max_attempts):
        return "attempts_exhausted"
    return "ok" if row["account_ok"] else "account_changed"


def record_failed_attempt(conn, challenge: Challenge) -> int:
    return int(PostgresPlatformMfaDesk(conn).count_attempt({"id": challenge.id}))


def consume_challenge(conn, challenge: Challenge) -> None:
    PostgresPlatformMfaDesk(conn).consume_challenge({"id": challenge.id})


# ---------------------------------------------------------------- enrolment

def start_enrollment(conn, cipher: MfaCipher, *, user_id, account: str) -> dict:
    """New pending secret (replaces an unconfirmed one). Returned once, to the account owner, during enrolment only."""
    if active_factor(conn, user_id) is not None:
        raise ValueError("ALREADY_ENROLLED")
    PostgresPlatformMfaDesk(conn).revoke_pending_factors({"u": str(user_id)})
    secret = new_totp_secret()
    PostgresPlatformMfaDesk(conn).create_factor({"u": str(user_id), "c": cipher.encrypt(secret, owner=str(user_id))})
    uri = provisioning_uri(secret, account)
    return {"secret": secret, "otpauth_uri": uri, "qr_svg": qr_svg(uri)}


def _store_recovery_codes(conn, *, user_id, factor_id) -> list[str]:
    PostgresPlatformMfaDesk(conn).revoke_recovery_codes({"u": str(user_id)})
    codes = new_recovery_codes()
    for code in codes:
        PostgresPlatformMfaDesk(conn).add_recovery_code({"u": str(user_id), "f": str(factor_id), "h": hash_recovery_code(code)})
    return codes


def confirm_enrollment(conn, cipher: MfaCipher, *, user_id, code: str, diag: dict | None = None) -> list[str] | None:
    """Activates the pending factor when the first code is valid; returns the recovery codes (shown once).
    `diag` receives the reason of a refusal for the server log (missing_pending, format, clock_skew + offset, invalid)."""
    diag = {} if diag is None else diag
    pending = PostgresPlatformMfaDesk(conn).locked_pending_factor({"u": str(user_id)})
    if pending is None:
        diag["reason"] = "missing_pending"
        return None
    secret = _decrypt(cipher, pending["secret_ciphertext"], user_id)
    step = match_totp(secret, code, last_used_step=0)
    if step is None:
        diag["reason"], diag["offset_steps"] = diagnose_totp(secret, code, last_used_step=0)
        return None
    PostgresPlatformMfaDesk(conn).activate_factor({"id": pending["id"], "s": step})
    return _store_recovery_codes(conn, user_id=user_id, factor_id=pending["id"])


# ---------------------------------------------------------------- verification

def verify_totp(conn, cipher: MfaCipher, *, user_id, code: str, diag: dict | None = None) -> bool:
    diag = {} if diag is None else diag
    factor = active_factor(conn, user_id, lock=True)
    if factor is None:
        diag["reason"] = "missing_factor"
        return False
    secret = _decrypt(cipher, factor["secret_ciphertext"], user_id)
    step = match_totp(secret, code, last_used_step=int(factor["last_used_step"]))
    if step is None:
        diag["reason"], diag["offset_steps"] = diagnose_totp(secret, code, last_used_step=int(factor["last_used_step"]))
        return False
    # Compare-and-set: two concurrent requests with the same code cannot both succeed.
    return PostgresPlatformMfaDesk(conn).advance_step({"id": factor["id"], "s": step}) == 1


def use_recovery_code(conn, *, user_id, code: str) -> int | None:
    """Consumes a matching recovery code; returns how many remain, or None when no usable code matches."""
    if active_factor(conn, user_id) is None:
        return None
    rows = PostgresPlatformMfaDesk(conn).unused_recovery_codes({"u": str(user_id)})
    matched = None
    for row in rows:
        if verify_recovery_code(code, row["code_hash"]) and matched is None:
            matched = row["id"]
    if matched is None:
        return None
    if PostgresPlatformMfaDesk(conn).use_recovery_code({"id": matched}) != 1:
        return None
    return len(rows) - 1


def regenerate_recovery_codes(conn, *, user_id) -> list[str] | None:
    factor = active_factor(conn, user_id)
    return None if factor is None else _store_recovery_codes(conn, user_id=user_id, factor_id=factor["id"])


def status(conn, user_id) -> dict:
    factor = active_factor(conn, user_id)
    remaining = PostgresPlatformMfaDesk(conn).recovery_code_count({"u": str(user_id)}) if factor else 0
    return {"enrolled": factor is not None, "method": "TOTP" if factor else None,
            "confirmed_at": factor["confirmed_at"] if factor else None, "recovery_codes_remaining": int(remaining)}


def reset(conn, *, user_id, reason: str) -> dict:
    """Removes the factor of an account (another Manager, audited by the caller): the next sign-in enrols again."""
    factors = PostgresPlatformMfaDesk(conn).revoke_factors({"u": str(user_id), "r": reason[:64]})
    codes = PostgresPlatformMfaDesk(conn).revoke_all_recovery_codes({"u": str(user_id)})
    PostgresPlatformMfaDesk(conn).consume_challenges({"u": str(user_id)})
    return {"factors_revoked": factors, "recovery_codes_revoked": codes}


# ---------------------------------------------------------------- step-up (recent confirmation of a code)

def mark_step_up(conn, session_id) -> None:
    PostgresPlatformMfaDesk(conn).mark_stepup({"id": str(session_id)})


def recent_step_up(conn, session_id, seconds: int) -> bool:
    return PostgresPlatformMfaDesk(conn).recent_stepup({"id": str(session_id), "s": int(seconds)}) is not None


def notify_security(conn, *, user_id, title: str, body: str) -> None:
    """Security alert in the account's platform inbox (never contains a code or a secret)."""
    PostgresPlatformMfaDesk(conn).security_notification({"u": str(user_id), "t": title[:180], "b": body})
