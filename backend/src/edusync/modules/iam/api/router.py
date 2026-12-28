from __future__ import annotations

import logging

from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response, Cookie
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from edusync.adapters.organisation_read_model import organisation_access
from edusync.adapters.postgres_iam_sessions import PostgresIamSessionDesk
from edusync.adapters.postgres_authorization import PostgresAuthorizationRepository
from edusync.adapters.postgres_repositories import (
    PostgresMembershipRepository,
    PostgresSchoolRepository,
    PostgresUserRepository,
)
from edusync.bootstrap.dependencies import get_services, platform_account_suspended, require_platform_actor, require_school_actor
from edusync.bootstrap.services import AppServices
from edusync.bootstrap.settings import is_protected_env
from edusync.shared.application.context import ActorContext
from edusync.modules.organisations.api.session import require_organisation_actor
from edusync.modules.organisations.domain.members import ROLES as ORGANISATION_ROLES, OrganisationActor
from edusync.modules.platform.domain.school import SchoolStatus
from edusync.shared.infrastructure.security import create_access_token, verify_password, hash_password
from edusync.shared.infrastructure.login_guard import LoginAttemptGuard
from datetime import datetime, timezone
from edusync.shared.infrastructure.persistent_sessions import new_session_token, hash_token, hash_user_agent, describe_user_agent
from edusync.adapters.postgres_platform_mfa import platform_mfa
from edusync.modules.iam.domain.second_factor import MfaSecretUnreadable
from edusync.adapters.postgres_account_links import account_links, email_available
from edusync.modules.iam.domain.account_links import INVITATION, NEUTRAL_REFUSAL, PASSWORD_RESET, PLATFORM_HELP, PLATFORM_HELP_SUBJECT
from edusync.shared.infrastructure.mfa import DIGITS as MFA_DIGITS, ISSUER as MFA_ISSUER, STEP_SECONDS as MFA_PERIOD

log = logging.getLogger("edusync.iam")
router = APIRouter(tags=["Authentification"])
# Unknown accounts still pay one Argon2 verification so response time does not reveal which emails exist.
_DUMMY_PASSWORD_HASH = hash_password(new_session_token()[0])


def _set_session_cookie(response: Response, services: AppServices, raw: str, expires_at: datetime | None) -> None:
    """Opaque device credential, issued on sign-in or space change. The browser lifetime is fixed at issuance
    and capped by the server-side expiry when configured."""
    max_age = services.settings.session_cookie_max_age_days * 86400
    if expires_at is not None:
        max_age = min(max_age, max(0, int((expires_at - datetime.now(timezone.utc)).total_seconds())))
    response.set_cookie(services.settings.persistent_session_cookie, raw, max_age=max_age, httponly=True, secure=is_protected_env(services.settings.env), samesite="lax", path="/api/v1/auth")


def _new_device_session(conn, settings, *, user, school=None, membership=None, organisation_id=None, user_agent: str = "", mfa_method: str | None = None,
                        mfa_required: bool = False, mfa_verified_at: datetime | None = None) -> tuple[str, str, datetime]:
    raw_session, session_hash = new_session_token()
    # A sign-in that has just passed the second factor also counts as a fresh confirmation (step-up) for a few minutes.
    row = PostgresIamSessionDesk(conn).create_device_session({
        "uid": str(user.id), "sid": str(school.id) if school else None, "mid": str(membership.id) if membership else None,
        "oid": str(organisation_id) if organisation_id else None,
        "th": session_hash, "label": describe_user_agent(user_agent), "uah": hash_user_agent(user_agent), "uv": user.version,
        "mv": membership.version if membership else None, "days": settings.session_absolute_days, "mfa": mfa_method, "req": bool(mfa_required),
        "mva": mfa_verified_at})
    return raw_session, str(row[0]), row[1]


def _retire_browser_session(conn, request: Request, services: AppServices, user_id) -> None:
    """A new space opened in this browser replaces the session this browser already holds for the same account
    (change of space, sign-in again): sessions never pile up for one browser."""
    raw = request.cookies.get(services.settings.persistent_session_cookie)
    if raw:
        PostgresIamSessionDesk(conn).revoke_replaced_sessions({"u": str(user_id), "th": hash_token(raw)})


def _issue_platform_session(conn, services: AppServices, request: Request, response: Response, user, *, mfa_method: str | None,
                            mfa_verified_at: datetime | None = None) -> dict:
    """Platform device session + access token. Reached only after the password and, under option B, the second factor."""
    _retire_browser_session(conn, request, services, user.id)
    raw_session, session_id, session_expires = _new_device_session(conn, services.settings, user=user, user_agent=request.headers.get("user-agent", ""), mfa_method=mfa_method,
                                                                   mfa_required=platform_mfa(conn, services.settings).mfa_needed(user.id), mfa_verified_at=mfa_verified_at)
    # The access token is bound to its device session ("sid"), so logout/revocation is immediate.
    token = create_access_token(
        subject=str(user.id), secret=services.settings.jwt_secret,
        issuer=services.settings.jwt_issuer, audience=services.settings.jwt_audience,
        minutes=services.settings.access_token_minutes,
        claims={"scope": "platform", "user_version": user.version, "sid": str(session_id)},
    )
    _set_session_cookie(response, services, raw_session, session_expires)
    return {
        "access_token": token, "token_type": "bearer",
        "expires_in": services.settings.access_token_minutes * 60,
        "scope": "PLATFORM",
        "user": {"id": str(user.id), "email": user.email, "full_name": user.full_name},
    }


def _school_currency(services: AppServices, school_id) -> str:
    """Owner 2026-12-15 (ASDI LA BONNE SEMENCE, an école in dollars): the money screens open in the school's own currency, the one
    its tuition is billed in, instead of always FC. Read in the school's own tenant context (fee_types is RLS-forced); FC when
    the school has no fee yet or the read fails, so the login itself never depends on it."""
    try:
        with services.tenant_db.tenant_transaction(school_id=school_id) as tenant:
            row = PostgresIamSessionDesk(tenant).school_currency({"s": str(school_id)})
    except Exception:
        log.warning("school currency unavailable at login", exc_info=True)
        return "CDF"
    return row[0] if row and row[0] in ("CDF", "USD") else "CDF"


def _issue_school_session(conn, services: AppServices, request: Request, response: Response, user, school, membership, *,
                          mfa_method: str | None, mfa_required: bool = False, mfa_verified_at: datetime | None = None) -> dict:
    from edusync.adapters.postgres_visibility import narrow as _visibility_narrow
    permissions = _visibility_narrow(conn, school.id, user.id, PostgresMembershipRepository(conn).permissions(membership.id))
    _retire_browser_session(conn, request, services, user.id)
    raw_session, session_id, session_expires = _new_device_session(conn, services.settings, user=user, school=school, membership=membership, user_agent=request.headers.get("user-agent", ""),
                                                                   mfa_method=mfa_method, mfa_required=mfa_required, mfa_verified_at=mfa_verified_at)
    token = create_access_token(
        subject=str(user.id), secret=services.settings.jwt_secret,
        issuer=services.settings.jwt_issuer, audience=services.settings.jwt_audience,
        minutes=services.settings.access_token_minutes,
        claims={
            "scope": "school",
            "school_id": str(school.id),
            "membership_id": str(membership.id),
            "user_version": user.version,
            "membership_version": membership.version,
            "sid": str(session_id),
        },
    )
    _set_session_cookie(response, services, raw_session, session_expires)
    return {
        "access_token": token, "token_type": "bearer",
        "expires_in": services.settings.access_token_minutes * 60,
        "scope": "SCHOOL",
        "user": {"id": str(user.id), "email": user.email, "full_name": user.full_name},
        "school": {"id": str(school.id), "code": school.code, "name": school.name, "currency": _school_currency(services, school.id)},
        "permissions": sorted(permissions),
    }


def _issue_organisation_session(conn, services: AppServices, request: Request, response: Response, user, space: OrganisationActor, *,
                                mfa_method: str | None, mfa_required: bool = False, mfa_verified_at: datetime | None = None) -> dict:
    """The space of an organisation: the token names it, the server asks again who the person is there at every request."""
    _retire_browser_session(conn, request, services, user.id)
    raw_session, session_id, session_expires = _new_device_session(conn, services.settings, user=user, organisation_id=space.organisation_id,
                                                                   user_agent=request.headers.get("user-agent", ""), mfa_method=mfa_method,
                                                                   mfa_required=mfa_required, mfa_verified_at=mfa_verified_at)
    token = create_access_token(
        subject=str(user.id), secret=services.settings.jwt_secret, issuer=services.settings.jwt_issuer, audience=services.settings.jwt_audience,
        minutes=services.settings.access_token_minutes,
        claims={"scope": "organisation", "organisation_id": str(space.organisation_id), "user_version": user.version, "sid": str(session_id)})
    _set_session_cookie(response, services, raw_session, session_expires)
    return {"access_token": token, "token_type": "bearer", "expires_in": services.settings.access_token_minutes * 60, "scope": "ORGANISATION",
            "user": {"id": str(user.id), "email": user.email, "full_name": user.full_name}, "organisation": _organisation_json(space)}


def _organisation_json(space: OrganisationActor) -> dict:
    return {"id": str(space.organisation_id), "code": space.organisation_code, "name": space.organisation_name, "role_label": ORGANISATION_ROLES[space.role]}


class LoginInput(BaseModel):
    email: str = Field(min_length=3, max_length=320)
    password: str = Field(min_length=1, max_length=512)
    # AUTO: the context is derived from the account after authentication (no school code to type).
    scope: Literal["AUTO", "PLATFORM", "SCHOOL", "ORGANISATION"] = "AUTO"
    school_code: str | None = Field(default=None, max_length=32)
    organisation_code: str | None = Field(default=None, max_length=32)


def _login_contexts(conn, user_id) -> list[dict]:
    """Every context this account may open: active schools, active organisations, the platform console."""
    rows = PostgresIamSessionDesk(conn).my_schools({"u": str(user_id)})
    out = [{"scope": "SCHOOL", "school_code": r["code"], "label": r["name"]} for r in rows]
    out += [{"scope": "ORGANISATION", "school_code": None, "organisation_code": o["code"], "label": o["name"]} for o in organisation_access(conn).spaces(user_id)]
    platform = PostgresIamSessionDesk(conn).is_platform_member({"u": str(user_id)})
    if platform and not platform_account_suspended(conn, user_id):
        out.append({"scope": "PLATFORM", "school_code": None, "label": "Plateforme EduSync — administration"})
    return out


def _assert_same_origin(request: Request, services: AppServices) -> None:
    """CSRF defence for cookie-authenticated endpoints (refresh, logout, logout-all, login): a browser always sends
    Origin on POST; a foreign origin is refused. SameSite=Lax is the first layer, this is the second."""
    origin = request.headers.get("origin")
    if not origin:
        if request.headers.get("sec-fetch-site", "same-origin") not in {"same-origin", "same-site", "none"}:
            raise HTTPException(403, "Origine refusée")
        return
    host = request.headers.get("host", "")
    allowed = set(services.settings.cors_origin_list) | {f"http://{host}", f"https://{host}"}
    if origin not in allowed:
        raise HTTPException(403, "Origine refusée")


def _ask_second_factor(conn, services: AppServices, user, scope: str, **space) -> dict:
    """No session before the code: an opaque step token that only opens the space asked for."""
    factor = platform_mfa(conn, services.settings)
    purpose = "LOGIN" if factor.enrolled(user.id) else "ENROLL"
    step = factor.create_challenge(user_id=user.id, user_version=user.version, purpose=purpose, scope=scope, **space)
    return {"mfa_required": purpose == "LOGIN", "mfa_enrollment_required": purpose == "ENROLL", "mfa_token": step,
            "expires_in": services.settings.mfa_challenge_seconds, "scope": scope, "methods": ["TOTP", "RECOVERY_CODE"] if purpose == "LOGIN" else ["TOTP"]}


@router.post("/login")
def login(body: LoginInput, request: Request, response: Response, services: AppServices = Depends(get_services)):
    _assert_same_origin(request, services)
    ip = request.client.host if request.client else "unknown"
    guard = LoginAttemptGuard(services.settings.redis_url, window_seconds=services.settings.login_window_seconds, max_attempts=services.settings.login_max_attempts, lock_seconds=services.settings.login_lock_seconds)
    decision = guard.check(body.email, ip)
    if not decision.allowed:
        raise HTTPException(status_code=429, detail="Connexion temporairement indisponible", headers={"Retry-After": str(decision.retry_after)})
    # IAM lookup is global and therefore uses the dedicated platform/IAM database role.
    with services.platform_db.platform_transaction() as conn:
        users = PostgresUserRepository(conn)
        schools = PostgresSchoolRepository(conn)
        memberships = PostgresMembershipRepository(conn)
        user = users.get_by_email(body.email)
        password_ok = verify_password(body.password, user.password_hash if user is not None else _DUMMY_PASSWORD_HASH)
        if user is None or not user.active or not password_ok:
            guard.failure(body.email, ip)
            raise HTTPException(status_code=401, detail="Connexion impossible")
        guard.success(body.email, ip)

        # N2 (owner decision 2026-10-14): a temporary password set by a school must be replaced before any session.
        if PostgresIamSessionDesk(conn).must_change_password({"u": str(user.id)}):
            step_token = platform_mfa(conn, services.settings).create_challenge(user_id=user.id, user_version=user.version, purpose="PASSWORD")
            return {"password_change_required": True, "change_token": step_token, "expires_in": services.settings.mfa_challenge_seconds}

        if body.scope == "AUTO":
            contexts = _login_contexts(conn, user.id)
            if not contexts:
                raise HTTPException(status_code=403, detail="Connexion impossible")
            if len(contexts) > 1:
                # No session yet: the client asks the user which space to open, then signs in with that choice.
                return {"choice_required": True, "contexts": contexts}
            body = body.model_copy(update={"scope": contexts[0]["scope"], "school_code": contexts[0]["school_code"],
                                           "organisation_code": contexts[0].get("organisation_code")})

        if body.scope == "PLATFORM":
            authz = PostgresAuthorizationRepository(conn)
            assignments = authz.effective_role_assignments(user.id, None)
            roles = authz.roles({a.role_id for a in assignments})
            if not any(r.level.value == 'PLATFORM' and r.status.value == 'ACTIVE' for r in roles.values()) or platform_account_suspended(conn, user.id):
                raise HTTPException(status_code=403, detail="Connexion impossible")
            if platform_mfa(conn, services.settings).mfa_needed(user.id):
                # Option B: no session, no cookie, no access token before the second factor. The client receives an
                # opaque single-use step token, valid a few minutes, that only the /auth/mfa/* routes accept.
                purpose = "LOGIN" if platform_mfa(conn, services.settings).enrolled(user.id) else "ENROLL"
                step_token = platform_mfa(conn, services.settings).create_challenge(user_id=user.id, user_version=user.version, purpose=purpose)
                return {"mfa_required": purpose == "LOGIN", "mfa_enrollment_required": purpose == "ENROLL", "mfa_token": step_token,
                        "expires_in": services.settings.mfa_challenge_seconds, "scope": "PLATFORM",
                        "methods": ["TOTP", "RECOVERY_CODE"] if purpose == "LOGIN" else ["TOTP"]}
            return _issue_platform_session(conn, services, request, response, user, mfa_method=None)

        if body.scope == "ORGANISATION":
            space = organisation_access(conn).by_code(user.id, body.organisation_code)
            if space is None:
                raise HTTPException(status_code=403, detail="Connexion impossible")
            if platform_mfa(conn, services.settings).mfa_required_everywhere(user.id):
                return _ask_second_factor(conn, services, user, "ORGANISATION", organisation_id=space.organisation_id)
            return _issue_organisation_session(conn, services, request, response, user, space, mfa_method=None)

        code = (body.school_code or "").strip().upper()
        if not code:
            raise HTTPException(status_code=422, detail="school_code obligatoire pour une connexion école")
        school = schools.get_by_code(code)
        if school is None or school.status != SchoolStatus.ACTIVE:
            raise HTTPException(status_code=403, detail="Connexion impossible")
        membership = memberships.get_for_user_school(user.id, school.id)
        if membership is None or not membership.active:
            raise HTTPException(status_code=403, detail="Connexion impossible")
        if platform_mfa(conn, services.settings).mfa_required_everywhere(user.id):
            # Owner decision 2026-10-13: an account equipped with a second factor (or holding a platform role) gives it
            # in the school space too. Ordinary school accounts never reach this branch.
            purpose = "LOGIN" if platform_mfa(conn, services.settings).enrolled(user.id) else "ENROLL"
            step_token = platform_mfa(conn, services.settings).create_challenge(user_id=user.id, user_version=user.version, purpose=purpose,
                                                       scope="SCHOOL", school_id=school.id, membership_id=membership.id)
            return {"mfa_required": purpose == "LOGIN", "mfa_enrollment_required": purpose == "ENROLL", "mfa_token": step_token,
                    "expires_in": services.settings.mfa_challenge_seconds, "scope": "SCHOOL",
                    "methods": ["TOTP", "RECOVERY_CODE"] if purpose == "LOGIN" else ["TOTP"]}
        return _issue_school_session(conn, services, request, response, user, school, membership, mfa_method=None)


# ---------------------------------------------------------------- second factor (option B, platform accounts)

class MfaStepInput(BaseModel):
    mfa_token: str = Field(min_length=20, max_length=128)


class MfaVerifyInput(MfaStepInput):
    code: str | None = Field(default=None, max_length=16)
    recovery_code: str | None = Field(default=None, max_length=32)


class MfaConfirmInput(MfaStepInput):
    code: str = Field(min_length=6, max_length=16)


class MfaReauthInput(BaseModel):
    code: str = Field(min_length=6, max_length=16)


_MFA_EXPIRED = "Vérification expirée : reconnectez-vous."
_MFA_WRONG = "Code de vérification incorrect. Vérifiez l’heure de votre téléphone, puis saisissez le nouveau code."
_MFA_LOCKED = "Trop de codes incorrects. Pour votre sécurité, réessayez dans quelques minutes."
_MFA_UNAVAILABLE = "Validation en deux étapes momentanément indisponible (configuration du serveur). Contactez l’administrateur."
_mfa_log = logging.getLogger("edusync.security.mfa")


def _log_mfa(event: str, **fields) -> None:
    """One line per second-factor refusal: reason codes only — never a code, a secret or a token."""
    _mfa_log.warning("%s %s", event, " ".join(f"{k}={v}" for k, v in fields.items() if v is not None))


def _mfa_guard(services: AppServices) -> LoginAttemptGuard:
    s = services.settings
    return LoginAttemptGuard(s.redis_url, window_seconds=s.mfa_lock_seconds, max_attempts=s.mfa_max_attempts, lock_seconds=s.mfa_lock_seconds, namespace="mfa", per_ip=False)


def _platform_access_ok(conn, user_id) -> bool:
    """The account may still open the console (role not revoked, account not suspended since the password step)."""
    return bool(PostgresIamSessionDesk(conn).is_platform_member({"u": str(user_id)})) \
        and not platform_account_suspended(conn, user_id)


def _challenge_space_ok(conn, challenge) -> bool:
    """The space the step will open is still open to this account (role, suspension, school, membership)."""
    if challenge.scope == "PLATFORM":
        return _platform_access_ok(conn, challenge.user_id)
    if challenge.scope == "ORGANISATION":
        return organisation_access(conn).actor(challenge.organisation_id, challenge.user_id) is not None
    school = PostgresSchoolRepository(conn).get(challenge.school_id)
    membership = PostgresMembershipRepository(conn).get(challenge.membership_id)
    return bool(school and school.status == SchoolStatus.ACTIVE and membership and membership.active and membership.user_id == challenge.user_id)


def _open_space(conn, services: AppServices, request: Request, response: Response, user, challenge, *, mfa_method: str) -> dict:
    if challenge.scope == "ORGANISATION":
        space = organisation_access(conn).actor(challenge.organisation_id, user.id)
        return _issue_organisation_session(conn, services, request, response, user, space, mfa_method=mfa_method, mfa_required=True)
    if challenge.scope == "SCHOOL":
        school = PostgresSchoolRepository(conn).get(challenge.school_id)
        membership = PostgresMembershipRepository(conn).get(challenge.membership_id)
        return _issue_school_session(conn, services, request, response, user, school, membership, mfa_method=mfa_method, mfa_required=True)
    return _issue_platform_session(conn, services, request, response, user, mfa_method=mfa_method)


def _raise_mfa_outcome(outcome: tuple[str, int]) -> None:
    kind, value = outcome
    if kind == "unavailable":
        raise HTTPException(status_code=503, detail=_MFA_UNAVAILABLE)
    if kind == "locked":
        raise HTTPException(status_code=429, detail=_MFA_LOCKED, headers={"Retry-After": str(max(1, value))})
    if kind == "wrong" and value > 0:
        raise HTTPException(status_code=400, detail=_MFA_WRONG)
    raise HTTPException(status_code=401, detail=_MFA_EXPIRED)


@router.post("/mfa/verify")
def mfa_verify(body: MfaVerifyInput, request: Request, response: Response, services: AppServices = Depends(get_services)):
    """Second step of a platform sign-in: a TOTP code or a single-use recovery code creates the device session."""
    _assert_same_origin(request, services)
    response.headers["Cache-Control"] = "no-store"
    if bool((body.code or "").strip()) == bool((body.recovery_code or "").strip()):
        raise HTTPException(status_code=422, detail="Saisissez soit le code à 6 chiffres, soit un code de secours.")
    ip = request.client.host if request.client else "unknown"
    method = "TOTP" if (body.code or "").strip() else "RECOVERY_CODE"
    outcome = ("expired", 0)
    # Failures are written in this transaction, which commits before the refusal is answered.
    with services.platform_db.platform_transaction() as conn:
        challenge = platform_mfa(conn, services.settings).load_challenge(body.mfa_token, "LOGIN")
        if challenge is not None and _challenge_space_ok(conn, challenge):
            guard = _mfa_guard(services)
            decision = guard.check(str(challenge.user_id), ip)
            if not decision.allowed:
                _log_mfa("mfa_verify_refused", reason="rate_limited", user=challenge.user_id)
                platform_mfa(conn, services.settings).security_audit(user_id=challenge.user_id, action="MFA_LOCKED", detail={"method": method}, rejected=True)
                outcome = ("locked", decision.retry_after)
            else:
                user = PostgresUserRepository(conn).get(challenge.user_id)
                remaining = None
                diag: dict = {}
                if method == "TOTP":
                    try:
                        ok = platform_mfa(conn, services.settings).verify_totp(user_id=user.id, code=body.code or "", diag=diag)
                    except MfaSecretUnreadable:
                        _log_mfa("mfa_verify_refused", reason="decrypt_failure", user=user.id)
                        platform_mfa(conn, services.settings).security_audit(user_id=user.id, action="MFA_FAILED", detail={"method": method, "reason": "decrypt_failure"}, rejected=True)
                        outcome = ("unavailable", 0)
                        ok = None
                else:
                    remaining = platform_mfa(conn, services.settings).use_recovery_code(user_id=user.id, code=body.recovery_code or "")
                    ok = remaining is not None
                if ok:
                    guard.success(str(user.id), ip)
                    platform_mfa(conn, services.settings).consume_challenge(challenge)
                    platform_mfa(conn, services.settings).security_audit(user_id=user.id, action="MFA_RECOVERY_CODE_USED" if remaining is not None else "MFA_VERIFIED",
                                                detail={"method": method, **({"recovery_codes_remaining": remaining} if remaining is not None else {})})
                    result = _open_space(conn, services, request, response, user, challenge, mfa_method=method)
                    if remaining is not None:
                        result["recovery_codes_remaining"] = remaining
                    return result
                if ok is not None:
                    guard.failure(str(user.id), ip)
                    left = max(0, services.settings.mfa_max_attempts - platform_mfa(conn, services.settings).record_failed_attempt(challenge))
                    _log_mfa("mfa_verify_refused", method=method, reason=diag.get("reason", "invalid" if method == "RECOVERY_CODE" else "replay"),
                             offset_steps=diag.get("offset_steps"), attempts_left=left, user=user.id)
                    platform_mfa(conn, services.settings).security_audit(user_id=user.id, action="MFA_FAILED", detail={"method": method, "attempts_left": left,
                                                "reason": diag.get("reason"), "offset_steps": diag.get("offset_steps")}, rejected=True)
                    outcome = ("wrong", left)
        else:
            _log_mfa("mfa_verify_refused", reason="challenge_" + platform_mfa(conn, services.settings).challenge_refusal(body.mfa_token, "LOGIN")
                     if challenge is None else "space_closed")
    _raise_mfa_outcome(outcome)


@router.post("/mfa/enroll/start")
def mfa_enroll_start(body: MfaStepInput, request: Request, response: Response, services: AppServices = Depends(get_services)):
    """Mandatory enrolment of a platform account without a factor: new secret, QR code and manual key (shown once)."""
    _assert_same_origin(request, services)
    response.headers["Cache-Control"] = "no-store"
    with services.platform_db.platform_transaction() as conn:
        challenge = platform_mfa(conn, services.settings).load_challenge(body.mfa_token, "ENROLL")
        if challenge is None or not _challenge_space_ok(conn, challenge):
            raise HTTPException(status_code=401, detail=_MFA_EXPIRED)
        user = PostgresUserRepository(conn).get(challenge.user_id)
        try:
            data = platform_mfa(conn, services.settings).start_enrollment(user_id=user.id, account=user.email)
        except ValueError:
            raise HTTPException(status_code=409, detail="La validation en deux étapes est déjà configurée : reconnectez-vous.")
        platform_mfa(conn, services.settings).security_audit(user_id=user.id, action="MFA_ENROLLMENT_STARTED")
    return {**data, "account": user.email, "issuer": MFA_ISSUER, "digits": MFA_DIGITS, "period": MFA_PERIOD}


@router.post("/mfa/enroll/confirm")
def mfa_enroll_confirm(body: MfaConfirmInput, request: Request, response: Response, services: AppServices = Depends(get_services)):
    """First valid code activates the factor, returns the recovery codes once and opens the session."""
    _assert_same_origin(request, services)
    response.headers["Cache-Control"] = "no-store"
    ip = request.client.host if request.client else "unknown"
    outcome = ("expired", 0)
    with services.platform_db.platform_transaction() as conn:
        challenge = platform_mfa(conn, services.settings).load_challenge(body.mfa_token, "ENROLL")
        if challenge is not None and _challenge_space_ok(conn, challenge):
            guard = _mfa_guard(services)
            decision = guard.check(str(challenge.user_id), ip)
            if not decision.allowed:
                _log_mfa("mfa_enroll_confirm_refused", reason="rate_limited", user=challenge.user_id)
                outcome = ("locked", decision.retry_after)
            else:
                user = PostgresUserRepository(conn).get(challenge.user_id)
                diag: dict = {}
                try:
                    codes = platform_mfa(conn, services.settings).confirm_enrollment(user_id=user.id, code=body.code, diag=diag)
                except MfaSecretUnreadable:
                    _log_mfa("mfa_enroll_confirm_refused", reason="decrypt_failure", user=user.id)
                    platform_mfa(conn, services.settings).security_audit(user_id=user.id, action="MFA_FAILED", detail={"method": "TOTP", "stage": "ENROLMENT", "reason": "decrypt_failure"}, rejected=True)
                    outcome = ("unavailable", 0)
                    codes = None
                    diag = {}
                if codes:
                    guard.success(str(user.id), ip)
                    platform_mfa(conn, services.settings).consume_challenge(challenge)
                    platform_mfa(conn, services.settings).security_audit(user_id=user.id, action="MFA_ENROLLED", detail={"method": "TOTP", "recovery_codes": len(codes)})
                    result = _open_space(conn, services, request, response, user, challenge, mfa_method="TOTP")
                    result["recovery_codes"] = codes
                    return result
                if diag:
                    guard.failure(str(user.id), ip)
                    left = max(0, services.settings.mfa_max_attempts - platform_mfa(conn, services.settings).record_failed_attempt(challenge))
                    _log_mfa("mfa_enroll_confirm_refused", reason=diag.get("reason"), offset_steps=diag.get("offset_steps"), attempts_left=left, user=user.id)
                    platform_mfa(conn, services.settings).security_audit(user_id=user.id, action="MFA_FAILED", detail={"method": "TOTP", "stage": "ENROLMENT", "attempts_left": left,
                                                "reason": diag.get("reason"), "offset_steps": diag.get("offset_steps")}, rejected=True)
                    outcome = ("wrong", left)
        else:
            _log_mfa("mfa_enroll_confirm_refused", reason="challenge_" + platform_mfa(conn, services.settings).challenge_refusal(body.mfa_token, "ENROLL")
                     if challenge is None else "space_closed")
    _raise_mfa_outcome(outcome)


@router.get("/platform/mfa")
def platform_mfa_status(actor: ActorContext = Depends(require_platform_actor), services: AppServices = Depends(get_services)):
    """Second-factor status of the signed-in platform account. Disabling it oneself is never offered (policy)."""
    with services.platform_db.platform_transaction() as conn:
        state = platform_mfa(conn, services.settings).status(actor.user_id)
    return {**state, "required": bool(services.settings.mfa_platform_required), "self_disable_allowed": False}


@router.post("/platform/mfa/recovery-codes")
def platform_mfa_regenerate(body: MfaReauthInput, request: Request, response: Response, actor: ActorContext = Depends(require_platform_actor),
                            services: AppServices = Depends(get_services)):
    """New recovery codes (the previous ones stop working), after a fresh TOTP code: a stolen session alone cannot do it."""
    response.headers["Cache-Control"] = "no-store"
    ip = request.client.host if request.client else "unknown"
    guard = _mfa_guard(services)
    decision = guard.check(str(actor.user_id), ip)
    if not decision.allowed:
        raise HTTPException(status_code=429, detail=_MFA_LOCKED, headers={"Retry-After": str(max(1, decision.retry_after))})
    with services.platform_db.platform_transaction() as conn:
        if platform_mfa(conn, services.settings).verify_totp(user_id=actor.user_id, code=body.code):
            codes = platform_mfa(conn, services.settings).regenerate_recovery_codes(user_id=actor.user_id)
            guard.success(str(actor.user_id), ip)
            platform_mfa(conn, services.settings).security_audit(user_id=actor.user_id, action="MFA_RECOVERY_CODES_REGENERATED", detail={"recovery_codes": len(codes or [])})
            return {"recovery_codes": codes}
        guard.failure(str(actor.user_id), ip)
        platform_mfa(conn, services.settings).security_audit(user_id=actor.user_id, action="MFA_FAILED", detail={"method": "TOTP", "stage": "RECOVERY_CODES"}, rejected=True)
    raise HTTPException(status_code=400, detail=_MFA_WRONG)


@router.post("/platform/mfa/step-up")
def platform_mfa_step_up(body: MfaReauthInput, request: Request, response: Response, actor: ActorContext = Depends(require_platform_actor),
                         services: AppServices = Depends(get_services)):
    """Confirms a fresh TOTP code on this device: sensitive actions are allowed for EDUSYNC_MFA_STEPUP_SECONDS."""
    response.headers["Cache-Control"] = "no-store"
    ip = request.client.host if request.client else "unknown"
    guard = _mfa_guard(services)
    decision = guard.check(str(actor.user_id), ip)
    if not decision.allowed:
        raise HTTPException(status_code=429, detail=_MFA_LOCKED, headers={"Retry-After": str(max(1, decision.retry_after))})
    with services.platform_db.platform_transaction() as conn:
        if platform_mfa(conn, services.settings).verify_totp(user_id=actor.user_id, code=body.code):
            platform_mfa(conn, services.settings).mark_step_up(actor.session_id)
            guard.success(str(actor.user_id), ip)
            platform_mfa(conn, services.settings).security_audit(user_id=actor.user_id, action="MFA_STEP_UP", detail={"method": "TOTP"})
            return {"confirmed": True, "valid_seconds": services.settings.mfa_stepup_seconds}
        guard.failure(str(actor.user_id), ip)
        platform_mfa(conn, services.settings).security_audit(user_id=actor.user_id, action="MFA_FAILED", detail={"method": "TOTP", "stage": "STEP_UP"}, rejected=True)
    raise HTTPException(status_code=400, detail=_MFA_WRONG)


class FirstPasswordInput(BaseModel):
    change_token: str = Field(min_length=20, max_length=128)
    new_password: str = Field(min_length=10, max_length=512)


@router.post("/password/first-change")
def first_password_change(body: FirstPasswordInput, request: Request, response: Response, services: AppServices = Depends(get_services)):
    """Replaces a temporary password (set by a school administrator) with the person's own. No session is opened here:
    the client signs in again with the new password, then follows the normal path (space choice, second factor)."""
    _assert_same_origin(request, services)
    response.headers["Cache-Control"] = "no-store"
    with services.platform_db.platform_transaction() as conn:
        challenge = platform_mfa(conn, services.settings).load_challenge(body.change_token, "PASSWORD")
        if challenge is None:
            raise HTTPException(status_code=401, detail="Étape expirée : reconnectez-vous avec le mot de passe provisoire.")
        user = PostgresUserRepository(conn).get(challenge.user_id)
        if verify_password(body.new_password, user.password_hash):
            raise HTTPException(status_code=422, detail="Choisissez un mot de passe différent du mot de passe provisoire.")
        PostgresIamSessionDesk(conn).set_own_password({"p": hash_password(body.new_password), "u": str(user.id), "v": user.version})
        platform_mfa(conn, services.settings).consume_challenge(challenge)
        platform_mfa(conn, services.settings).security_audit(user_id=user.id, action="PASSWORD_REPLACED_AFTER_TEMPORARY")
    return {"changed": True}


@router.get("/me")
def me(actor: ActorContext = Depends(require_school_actor)):
    return {
        "user_id": str(actor.user_id),
        "school_id": str(actor.school_id),
        "membership_id": str(actor.membership_id),
        "permissions": sorted(actor.permissions),
    }


class PasswordChangeInput(BaseModel):
    current_password: str = Field(min_length=1, max_length=512)
    new_password: str = Field(min_length=10, max_length=512)

def _security_audit(conn, *, user_id, action: str, school_id=None, detail: dict | None = None) -> None:
    """Security events of an account (password, sessions) are audited like any sensitive operation."""
    import json as _json
    PostgresIamSessionDesk(conn).security_audit({"sid": str(school_id) if school_id else None, "uid": str(user_id), "a": action, "d": _json.dumps(detail or {})})


def _change_password(services: AppServices, user_id, body: "PasswordChangeInput", school_id=None) -> dict:
    if body.current_password == body.new_password:
        raise HTTPException(status_code=422, detail="Le nouveau mot de passe doit être différent")
    with services.platform_db.platform_transaction() as conn:
        user = PostgresUserRepository(conn).get(user_id)
        if user is None or not user.active or not verify_password(body.current_password, user.password_hash):
            raise HTTPException(status_code=400, detail="Modification impossible")
        encoded = hash_password(body.new_password)
        result = PostgresIamSessionDesk(conn).change_password_versioned({"password_hash": encoded, "user_id": user_id, "version": user.version})
        n = PostgresIamSessionDesk(conn).revoke_sessions_password_changed({'uid': user_id})
        PostgresIamSessionDesk(conn).revoke_push_password_changed({'uid': user_id})
        if result.rowcount != 1:
            raise HTTPException(status_code=409, detail="Compte modifié; reconnectez-vous")
        account_links(conn, services.settings).revoke_open(user_id, PASSWORD_RESET, "PASSWORD_CHANGED")
        _security_audit(conn, user_id=user_id, action="PASSWORD_CHANGED", school_id=school_id, detail={"sessions_revoked": n})
        account_links(conn, services.settings).security_alert(user_id, "Le mot de passe de votre compte EduSync vient d’être modifié. Toutes vos sessions ont été fermées.")
    return {"status": "changed", "sessions_invalidated": True}


@router.post("/platform/password")
def change_platform_password(body: PasswordChangeInput, actor: ActorContext = Depends(require_platform_actor), services: AppServices = Depends(get_services)):
    """Platform accounts change their own password with the same guarantees as school accounts."""
    return _change_password(services, actor.user_id, body)


@router.post("/organisation/password")
def change_organisation_password(body: PasswordChangeInput, actor: OrganisationActor = Depends(require_organisation_actor), services: AppServices = Depends(get_services)):
    return _change_password(services, actor.user_id, body)


@router.post("/password")
def change_password(body: PasswordChangeInput, actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services)):
    return _change_password(services, actor.user_id, body, actor.school_id)


# ------------------------------------------------------------------ account links sent by e-mail
class ForgotPasswordInput(BaseModel):
    email: str = Field(min_length=5, max_length=320)


@router.post("/password/forgot", status_code=202)
def forgot_password(body: ForgotPasswordInput, request: Request, response: Response, services: AppServices = Depends(get_services)):
    """Always the same answer, whether the address exists or not (no account enumeration). A recovery link is e-mailed
    only to an active school account; a platform account receives a letter: a Manager Système sends the link. Rate limited."""
    _assert_same_origin(request, services)
    response.headers["Cache-Control"] = "no-store"
    neutral = {"status": "accepted", "detail": "Si un compte correspond à cette adresse, un lien de réinitialisation vient d’être envoyé."}
    if not email_available(services.settings):
        return neutral
    email = body.email.strip().lower()
    with services.platform_db.platform_transaction() as conn:
        user = PostgresIamSessionDesk(conn).user_for_reset({"e": email})
        if user:
            account_links(conn, services.settings).send(PASSWORD_RESET, user_id=user["id"], email=user["email"], full_name=user["full_name"])
            _security_audit(conn, user_id=user["id"], action="PASSWORD_RESET_REQUESTED")
        elif member := PostgresIamSessionDesk(conn).platform_member_for_help({"e": email}):
            account_links(conn, services.settings).security_alert(member, PLATFORM_HELP, subject=PLATFORM_HELP_SUBJECT)
            _security_audit(conn, user_id=member, action="PASSWORD_RESET_REQUESTED", detail={"answer": "MANAGER"})
    return neutral


class LinkPasswordInput(BaseModel):
    token: str = Field(min_length=20, max_length=200)
    new_password: str = Field(min_length=10, max_length=512)


@router.post("/password/reset")
def reset_password(body: LinkPasswordInput, request: Request, response: Response, services: AppServices = Depends(get_services)):
    """Single-use recovery link: new password, every session and push device of the account ends, open links die."""
    _assert_same_origin(request, services)
    response.headers["Cache-Control"] = "no-store"
    with services.platform_db.platform_transaction() as conn:
        token = account_links(conn, services.settings).consume(PASSWORD_RESET, body.token)
        if token is None:
            raise HTTPException(status_code=400, detail=NEUTRAL_REFUSAL)
        uid = token["user_id"]
        PostgresIamSessionDesk(conn).set_password_after_reset({"p": hash_password(body.new_password), "u": str(uid)})
        n = PostgresIamSessionDesk(conn).revoke_sessions_after_reset({"u": str(uid)})
        PostgresIamSessionDesk(conn).revoke_push_after_reset({"u": str(uid)})
        account_links(conn, services.settings).revoke_open(uid, PASSWORD_RESET, "USED_OTHER_LINK")
        _security_audit(conn, user_id=uid, action="PASSWORD_RESET_BY_EMAIL_LINK", detail={"sessions_revoked": n})
        account_links(conn, services.settings).security_alert(uid, "Le mot de passe de votre compte EduSync a été réinitialisé avec un lien envoyé par e-mail. Toutes vos sessions ont été fermées.")
        LoginAttemptGuard(services.settings.redis_url).success(PostgresIamSessionDesk(conn).user_email({"u": str(uid)}), "")
    return {"changed": True}


@router.get("/invitations/{token}")
def invitation_details(token: str, response: Response, services: AppServices = Depends(get_services)):
    """What the invitation page shows before acceptance: the name and the school (never the e-mail address)."""
    response.headers["Cache-Control"] = "no-store"
    with services.platform_db.platform_transaction() as conn:
        row = account_links(conn, services.settings).peek(INVITATION, token)
    if row is None:
        raise HTTPException(status_code=404, detail=NEUTRAL_REFUSAL)
    return {"valid": True, "full_name": row["full_name"], "school_name": row["school_name"]}


class LinkTokenInput(BaseModel):
    token: str = Field(min_length=20, max_length=200)


def _invitation_scope(conn, row) -> str:
    """PLATFORM when the invitation targets a platform member (no school), SCHOOL otherwise. Both choose a password:
    the platform then asks for the 6-digit code at the first sign-in (enrolment), schools follow their own policy."""
    if row["school_id"]:
        return "SCHOOL"
    member = PostgresIamSessionDesk(conn).is_platform_member_any({"u": str(row["user_id"])})
    return "PLATFORM" if member else "SCHOOL"


@router.post("/invitations/inspect")
def inspect_invitation(body: LinkTokenInput, request: Request, response: Response, services: AppServices = Depends(get_services)):
    """Same answer as GET /invitations/{token}, but the token travels in the body, never in a request line or a log
    (fix 2026-10-24: activation from the installed Android PWA). Expired, used, revoked and unknown links share one
    neutral refusal."""
    _assert_same_origin(request, services)
    response.headers["Cache-Control"] = "no-store"
    with services.platform_db.platform_transaction() as conn:
        row = account_links(conn, services.settings).peek(INVITATION, body.token)
        scope = _invitation_scope(conn, row) if row else None
    if row is None:
        log.info("invitation.inspect", extra={"result": "refused"})
        raise HTTPException(status_code=404, detail=NEUTRAL_REFUSAL)
    log.info("invitation.inspect", extra={"result": "valid", "scope": scope})
    return {"valid": True, "full_name": row["full_name"], "school_name": row["school_name"], "scope": scope}


@router.post("/invitations/accept")
def accept_invitation(body: LinkPasswordInput, request: Request, response: Response, services: AppServices = Depends(get_services)):
    """The invited person chooses a password: the account becomes usable; the link cannot be used again."""
    _assert_same_origin(request, services)
    response.headers["Cache-Control"] = "no-store"
    with services.platform_db.platform_transaction() as conn:
        token = account_links(conn, services.settings).consume(INVITATION, body.token)
        if token is None:
            raise HTTPException(status_code=400, detail=NEUTRAL_REFUSAL)
        PostgresIamSessionDesk(conn).set_first_password({"p": hash_password(body.new_password), "u": str(token["user_id"])})
        _security_audit(conn, user_id=token["user_id"], action="INVITATION_ACCEPTED", school_id=token["school_id"])
        # The person just proved possession of the link: the sign-in form is pre-filled with the address (fix 2026-10-24).
        email = PostgresIamSessionDesk(conn).user_email({"u": str(token["user_id"])})
        scope = _invitation_scope(conn, token)
    log.info("invitation.accept", extra={"result": "activated", "scope": scope})
    return {"activated": True, "email": email, "scope": scope}


@router.post('/refresh')
def refresh_session(request:Request,response:Response,services:AppServices=Depends(get_services)):
    # Compatibility note: ROTATED_TOKEN_REUSED was the former false-positive revocation reason. It is deliberately no
    # longer emitted: a stale rotated credential is refused without destroying the legitimate Chrome/PWA session.
    _assert_same_origin(request, services)
    raw=request.cookies.get(services.settings.persistent_session_cookie)
    if not raw: raise HTTPException(401,'Session à renouveler')
    th=hash_token(raw)
    cfg=services.settings
    # Revocations must be committed before answering 401, so they are decided in their own transaction.
    with services.platform_db.platform_transaction() as conn:
        revoked=PostgresIamSessionDesk(conn).expire_idle_session({'th':th,'idle':cfg.session_idle_days})
    if revoked:
        denied=JSONResponse(status_code=401,content={'detail':'Session à renouveler'})
        denied.delete_cookie(cfg.persistent_session_cookie,path='/api/v1/auth')
        return denied
    with services.platform_db.platform_transaction() as conn:
        row=PostgresIamSessionDesk(conn).live_session({'th':th})
        if not row:
            # A concurrent tab/PWA may have rotated the cookie while this frozen Chrome request was suspended. Tell the
            # client to retry with the cookie currently held by the browser; do not revoke the valid device session and
            # do not delete a newer cookie from a response to an older request.
            stale=PostgresIamSessionDesk(conn).replayed_token({'th':th})
            if stale:
                return JSONResponse(status_code=409,content={'detail':{'code':'STALE_REFRESH','message':'Renouvellement repris après la veille'}},
                                    headers={'X-EduSync-Session':'STALE_REFRESH','Retry-After':'0'})
            raise HTTPException(401,'Session à renouveler')
        if not row['active'] or int(row['user_version'])!=int(row['current_user_version']): raise HTTPException(401,'Session à renouveler')
        claims={'scope':'platform','user_version':row['current_user_version'],'sid':str(row['id'])}
        if row['school_id']:
            m=PostgresIamSessionDesk(conn).membership_state({'id':row['membership_id'],'uid':row['user_id'],'sid':row['school_id']})
            if not m or not m['active'] or int(row['membership_version'] or 0)!=int(m['version']): raise HTTPException(401,'Session à renouveler')
            # A suspended school gets no new token (the API would refuse it anyway): back to the sign-in screen.
            if PostgresIamSessionDesk(conn).school_status({'sid':row['school_id']})!='ACTIVE': raise HTTPException(401,'Session à renouveler')
            if row['mfa_required'] and row['mfa_verified_at'] is None: raise HTTPException(401,'Session à renouveler')
            claims.update({'scope':'school','school_id':str(row['school_id']),'membership_id':str(row['membership_id']),'membership_version':m['version']})
        elif row['organisation_id']:
            space=organisation_access(conn).actor(row['organisation_id'],row['user_id'])
            if space is None or (row['mfa_required'] and row['mfa_verified_at'] is None): raise HTTPException(401,'Session à renouveler')
            claims.update({'scope':'organisation','organisation_id':str(row['organisation_id'])})
        elif not PostgresIamSessionDesk(conn).is_platform_admin_role({'uid':row['user_id']}) or platform_account_suspended(conn,row['user_id']): raise HTTPException(401,'Session à renouveler')
        # Option B: a platform session opened without the second factor (before the policy, or by any bypass) is never renewed.
        elif row['mfa_verified_at'] is None and platform_mfa(conn, cfg).mfa_needed(row['user_id']): raise HTTPException(401,'Session à renouveler')
        token=create_access_token(subject=str(row['user_id']),secret=services.settings.jwt_secret,issuer=services.settings.jwt_issuer,audience=services.settings.jwt_audience,minutes=services.settings.access_token_minutes,claims=claims)
        # A refresh can succeed at the database while its response is lost. Keep the credential stable
        # and do not send Set-Cookie: a delayed refresh must not overwrite a later login or space change.
        PostgresIamSessionDesk(conn).touch_session({'id':row['id']})
        user_row=PostgresIamSessionDesk(conn).session_user({'id':row['user_id']})
        result={'access_token':token,'token_type':'bearer','expires_in':services.settings.access_token_minutes*60,'scope':claims['scope'].upper(),'user':dict(user_row)}
        if row['organisation_id']: result['organisation']=_organisation_json(space)
        if row['school_id']:
            school_row=PostgresIamSessionDesk(conn).session_school({'id':row['school_id']})
            from edusync.adapters.postgres_visibility import narrow as _visibility_narrow
            permissions=_visibility_narrow(conn,row['school_id'],row['user_id'],PostgresMembershipRepository(conn).permissions(row['membership_id']))
            result.update({'school':{**dict(school_row),'currency':_school_currency(services,row['school_id'])},'permissions':sorted(permissions)})   # 2026-12-15 : la devise survit au renouvellement de session (ouverture, rechargement)
        return result

@router.post('/logout',status_code=204)
def logout(request:Request,response:Response,services:AppServices=Depends(get_services)):
    _assert_same_origin(request, services)
    raw=request.cookies.get(services.settings.persistent_session_cookie)
    if raw:
        with services.platform_db.platform_transaction() as conn: PostgresIamSessionDesk(conn).logout_session({'th':hash_token(raw)})
    response.delete_cookie(services.settings.persistent_session_cookie,path='/api/v1/auth')

@router.get('/sessions')
def sessions(actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
    with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as c:
        rows=PostgresIamSessionDesk(c).my_sessions({'uid':actor.user_id,'sid':actor.school_id})
        return {'items':[dict(r) for r in rows]}

@router.post('/sessions/{session_id}/revoke',status_code=204)
def revoke_session(session_id:UUID,actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
    with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as c:
        PostgresIamSessionDesk(c).revoke_my_session({'id':str(session_id),'uid':actor.user_id,'sid':actor.school_id})


@router.post('/logout-all', status_code=204)
def logout_all(request: Request, response: Response, services: AppServices = Depends(get_services)):
    """Sign out of every device of this account (cookie-authenticated, CSRF-checked, audited)."""
    _assert_same_origin(request, services)
    raw = request.cookies.get(services.settings.persistent_session_cookie)
    if not raw:
        raise HTTPException(401, 'Session à renouveler')
    th = hash_token(raw)
    with services.platform_db.platform_transaction() as conn:
        uid = PostgresIamSessionDesk(conn).session_owner({'th': th})
        if uid is None:
            raise HTTPException(401, 'Session à renouveler')
        n = PostgresIamSessionDesk(conn).revoke_all_sessions({'u': str(uid)})
        PostgresIamSessionDesk(conn).revoke_all_push({'u': str(uid)})
        _security_audit(conn, user_id=uid, action='SESSIONS_REVOKED_ALL', detail={'sessions_revoked': n})
    response.delete_cookie(services.settings.persistent_session_cookie, path='/api/v1/auth')


@router.get('/platform/sessions')
def platform_sessions(request: Request, actor: ActorContext = Depends(require_platform_actor), services: AppServices = Depends(get_services)):
    """All devices of this platform account (its platform and school sessions alike: the account owns them)."""
    raw = request.cookies.get(services.settings.persistent_session_cookie)
    th = hash_token(raw) if raw else ''
    with services.platform_db.platform_transaction() as conn:
        rows = PostgresIamSessionDesk(conn).my_devices({'u': str(actor.user_id), 'th': th})
        return {'items': [dict(r) for r in rows]}


@router.post('/platform/sessions/{session_id}/revoke', status_code=204)
def platform_revoke_session(session_id: UUID, actor: ActorContext = Depends(require_platform_actor), services: AppServices = Depends(get_services)):
    with services.platform_db.platform_transaction() as conn:
        n = PostgresIamSessionDesk(conn).revoke_device({'id': str(session_id), 'u': str(actor.user_id)})
        if n:
            _security_audit(conn, user_id=actor.user_id, action='SESSION_REVOKED', detail={'session_id': str(session_id)})


# ---------------------------------------------------------------- profile photo (platform accounts, lot UX 2026-10)

_AVATAR_UNAVAILABLE = "Stockage des photos indisponible pour le moment. Réessayez plus tard."


@router.get("/platform/avatar")
def platform_avatar(request: Request, actor: ActorContext = Depends(require_platform_actor), services: AppServices = Depends(get_services)):
    """The signed-in account's own photo (never another account's): private cache, ETag."""
    with services.platform_db.platform_transaction() as conn:
        row = PostgresIamSessionDesk(conn).avatar({"u": str(actor.user_id)})
    if not row or not str(row["object_key"]).startswith(f"users/{actor.user_id}/avatar-"):
        raise HTTPException(404, "Aucune photo")
    etag = f'"{row["sha256"]}"'
    if request.headers.get("if-none-match") == etag:
        return Response(status_code=304, headers={"ETag": etag, "Cache-Control": "private, max-age=600"})
    if services.object_storage is None:
        raise HTTPException(503, _AVATAR_UNAVAILABLE)
    try:
        data = services.object_storage.get(row["object_key"])
    except Exception as exc:  # noqa: BLE001 — storage error: the client falls back to the initials
        raise HTTPException(503, _AVATAR_UNAVAILABLE) from exc
    return Response(content=data, media_type=row["content_type"], headers={"Cache-Control": "private, max-age=600", "ETag": etag, "X-Content-Type-Options": "nosniff"})


@router.put("/platform/avatar")
async def platform_avatar_upload(request: Request, actor: ActorContext = Depends(require_platform_actor), services: AppServices = Depends(get_services)):
    """Upload or replace the photo: decoded, cropped to a 256 px square and re-encoded (metadata stripped)."""
    from edusync.shared.infrastructure.avatars import AVATAR_MAX_UPLOAD, avatar_key, process_avatar
    if int(request.headers.get("content-length") or 0) > AVATAR_MAX_UPLOAD:
        raise HTTPException(413, "La photo dépasse 5 Mo.")
    data = await request.body()
    try:
        webp, digest = process_avatar(data)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    if services.object_storage is None:
        raise HTTPException(503, _AVATAR_UNAVAILABLE)
    key = avatar_key(actor.user_id, digest)
    try:
        services.object_storage.put(key, webp, content_type="image/webp", metadata={"user-id": str(actor.user_id), "purpose": "user-avatar"})
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(503, _AVATAR_UNAVAILABLE) from exc
    with services.platform_db.platform_transaction() as conn:
        PostgresIamSessionDesk(conn).save_avatar({"u": str(actor.user_id), "k": key, "h": digest, "n": len(webp)})
        _security_audit(conn, user_id=actor.user_id, action="USER_AVATAR_UPDATED", detail={"bytes": len(webp), "sha256": digest[:16]})
    return {"status": "saved", "version": digest[:16]}


@router.delete("/platform/avatar")
def platform_avatar_delete(actor: ActorContext = Depends(require_platform_actor), services: AppServices = Depends(get_services)):
    with services.platform_db.platform_transaction() as conn:
        row = PostgresIamSessionDesk(conn).delete_avatar({"u": str(actor.user_id)})
        if row:
            _security_audit(conn, user_id=actor.user_id, action="USER_AVATAR_REMOVED")
    if row and services.object_storage is not None:
        try:
            services.object_storage.delete(row[0])
        except Exception:  # noqa: BLE001 — the pointer is gone; an orphan object is harmless and private
            pass
    return {"status": "removed" if row else "none"}


# ---------------------------------------------------------------- profile photo of school accounts (owner request 2026-11-06)
# « Au niveau école, il n'y a pas moyen d'ajouter la photo comme au niveau plateforme. » Same storage and processing as
# the platform photo (one photo per person, whatever the space); a school account only ever reads or changes its own.

@router.get("/school/avatar")
def school_avatar(request: Request, actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services)):
    return platform_avatar(request, actor=actor, services=services)


@router.put("/school/avatar")
async def school_avatar_upload(request: Request, actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services)):
    return await platform_avatar_upload(request, actor=actor, services=services)


@router.delete("/school/avatar")
def school_avatar_delete(actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services)):
    return platform_avatar_delete(actor=actor, services=services)


@router.get("/school/avatar/version")
def school_avatar_version(actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services)):
    with services.platform_db.platform_transaction() as conn:
        digest = PostgresIamSessionDesk(conn).avatar_hash({"u": str(actor.user_id)})
    return {"avatar_version": digest[:16] if digest else None}


# ---------------------------------------------------------------- change of space without signing out (lot 2026-10)
#
# One identity, N memberships, N spaces, one persistent session. The persistent session (HttpOnly cookie, same origin)
# proves the identity; the target space is checked again by the server (platform role and status, or active school
# and active membership); a new device session bound to that space replaces the current one (the current one is
# revoked: no pile of sessions). The second-factor proof of the session is carried over (no new code to type for a
# switch), the step-up never is (a sensitive action still asks for a fresh code). Permissions are recomputed by the
# server for the new space: a platform role never leaks into a school, a school role never leaks into the platform.

class SwitchInput(BaseModel):
    scope: Literal["PLATFORM", "SCHOOL", "ORGANISATION"]
    school_code: str | None = Field(default=None, max_length=32)
    organisation_code: str | None = Field(default=None, max_length=32)


def _live_session(conn, request: Request, services: AppServices, *, lock: bool = False):
    raw = request.cookies.get(services.settings.persistent_session_cookie)
    if not raw:
        raise HTTPException(401, "Session à renouveler")
    th = hash_token(raw)
    row = PostgresIamSessionDesk(conn).platform_session({"th": th}, lock=lock)
    if not row or not row["active"] or int(row["user_version"]) != int(row["current_user_version"]):
        raise HTTPException(401, "Session à renouveler")
    return row


def _scope_of(session) -> str:
    return "SCHOOL" if session["school_id"] else "ORGANISATION" if session["organisation_id"] else "PLATFORM"


def _space_roles(conn, user_id) -> tuple[list[str], dict[str, list[str]]]:
    platform = [r[0] for r in PostgresIamSessionDesk(conn).platform_role_labels({"u": str(user_id)})]
    schools: dict[str, list[str]] = {}
    for code, label in PostgresIamSessionDesk(conn).school_role_labels({"u": str(user_id)}):
        schools.setdefault(code, []).append(label)
    return platform, schools


@router.get("/contexts")
def my_contexts(request: Request, response: Response, services: AppServices = Depends(get_services)):
    """The spaces this identity may open now (server truth) and the one the current session is bound to."""
    response.headers["Cache-Control"] = "no-store"
    with services.platform_db.platform_transaction() as conn:
        row = _live_session(conn, request, services)
        contexts = _login_contexts(conn, row["user_id"])
        platform_roles, school_roles = _space_roles(conn, row["user_id"])
        current_code = PostgresIamSessionDesk(conn).school_code({"s": str(row["school_id"])}) if row["school_id"] else None
        organisations = {o["code"]: o for o in organisation_access(conn).spaces(row["user_id"])}
    organisation_code = next((code for code, o in organisations.items() if o["id"] == row["organisation_id"]), None)
    current = {"scope": _scope_of(row), "school_code": current_code, "organisation_code": organisation_code}

    def roles(c: dict) -> list[str]:
        if c["scope"] == "ORGANISATION":
            return [organisations[c["organisation_code"]]["role_label"]]
        return platform_roles if c["scope"] == "PLATFORM" else school_roles.get(c["school_code"], [])
    items = [{**c, "roles": roles(c), "current": c["scope"] == current["scope"] and c["school_code"] == current["school_code"]
              and c.get("organisation_code") == organisation_code} for c in contexts]
    return {"contexts": items, "current": current, "current_valid": any(i["current"] for i in items)}


@router.post("/switch")
def switch_space(body: SwitchInput, request: Request, response: Response, services: AppServices = Depends(get_services)):
    _assert_same_origin(request, services)
    response.headers["Cache-Control"] = "no-store"
    with services.platform_db.platform_transaction() as conn:
        row = _live_session(conn, request, services, lock=True)
        user = PostgresUserRepository(conn).get(row["user_id"])
        school = membership = organisation = None
        if body.scope == "ORGANISATION":
            organisation = organisation_access(conn).by_code(user.id, body.organisation_code)
            allowed = organisation is not None
            needs_mfa = platform_mfa(conn, services.settings).mfa_required_everywhere(user.id)
        elif body.scope == "PLATFORM":
            allowed = _platform_access_ok(conn, user.id)
            needs_mfa = platform_mfa(conn, services.settings).mfa_needed(user.id)
        else:
            school = PostgresSchoolRepository(conn).get_by_code((body.school_code or "").strip().upper())
            membership = PostgresMembershipRepository(conn).get_for_user_school(user.id, school.id) if school else None
            allowed = bool(school and school.status == SchoolStatus.ACTIVE and membership and membership.active)
            needs_mfa = platform_mfa(conn, services.settings).mfa_required_everywhere(user.id)
        target = {"scope": body.scope, "school_code": school.code if school else None,
                  **({"organisation_code": organisation.organisation_code} if organisation else {})}
        if allowed:
            return _switch_to(conn, services, request, response, row, user, body, school, membership, organisation, needs_mfa, target)
    # the refusal is written in its own transaction (the one above is rolled back by the error)
    with services.platform_db.platform_transaction() as conn:
        platform_mfa(conn, services.settings).security_audit(user_id=row["user_id"], action="CONTEXT_SWITCH_REFUSED",
                                    detail={**target, "requested": (body.school_code or body.organisation_code or "")[:32] or None}, rejected=True)
    raise HTTPException(403, "Cet espace ne vous est pas (ou plus) ouvert.")


def _switch_to(conn, services, request, response, row, user, body, school, membership, organisation, needs_mfa, target) -> dict:
    """Opens the checked target space (the caller verified that it is open to this identity)."""
    if needs_mfa and row["mfa_verified_at"] is None:
        # the current session was opened without a second factor (school account): the target space asks for it
        return _ask_second_factor(conn, services, user, body.scope, school_id=school.id if school else None, membership_id=membership.id if membership else None,
                                  organisation_id=organisation.organisation_id if organisation else None)
    carried = row["mfa_verified_at"] if needs_mfa else None
    if body.scope == "PLATFORM":
        result = _issue_platform_session(conn, services, request, response, user, mfa_method=row["mfa_method"] if carried else None, mfa_verified_at=carried)
    elif body.scope == "ORGANISATION":
        result = _issue_organisation_session(conn, services, request, response, user, organisation, mfa_method=row["mfa_method"] if carried else None,
                                             mfa_required=needs_mfa, mfa_verified_at=carried)
    else:
        result = _issue_school_session(conn, services, request, response, user, school, membership, mfa_method=row["mfa_method"] if carried else None,
                                       mfa_required=needs_mfa, mfa_verified_at=carried)
    PostgresIamSessionDesk(conn).end_session_for_switch({"id": str(row["id"])})
    platform_mfa(conn, services.settings).security_audit(user_id=user.id, action="CONTEXT_SWITCHED", detail={"from": _scope_of(row), "to": body.scope, "organisation_code": target.get("organisation_code"),
                                                                                        "school_code": target["school_code"]})
    return result
