"""The parent's phone (owner, 2026-12-25). Read only, except his own password.

POST /parent/activate          phone + code of the school + password chosen → signed in
POST /parent/login             phone + password
POST /parent/refresh, /logout  the session of this phone (own cookie, apart from the staff's)
POST /parent/password          change his password
GET  /parent/home              his children, and what each school opened
GET  /parent/children/{id}/news | payments | results | presence | conduct      one child; a child of another family: 404
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field

from edusync.adapters.postgres_parent_gate import PostgresParentGate
from edusync.bootstrap.dependencies import get_services
from edusync.bootstrap.services import AppServices
from edusync.bootstrap.settings import is_protected_env
from edusync.modules.iam.api.router import _assert_same_origin
from edusync.modules.parents.api.session import Parent, ParentSecrets, access_token, client_ip, family_of, require_parent
from edusync.modules.parents.application.entry import Activate, EntryHandler, SignIn
from edusync.modules.parents.application.family import FamilyQueries
from edusync.modules.parents.domain.access import AccountExists, CodeRefused, phone_of
from edusync.modules.parents.ports.gate import Account
from edusync.shared.infrastructure.login_guard import LoginAttemptGuard
from edusync.shared.infrastructure.school_time import school_now
from edusync.shared.infrastructure.persistent_sessions import describe_user_agent, hash_token, new_session_token

router = APIRouter(tags=["Portail parents"])
COOKIE, PATH = "edusync_parent", "/api/v1/parent"
_TOO_MANY = "Trop d’essais. Pour votre sécurité, attendez quelques minutes puis réessayez."


class ActivateInput(BaseModel):
    phone: str = Field(min_length=6, max_length=24)
    code: str = Field(min_length=6, max_length=16)
    password: str = Field(min_length=1, max_length=128)
    forget_old: bool = False


class LoginInput(BaseModel):
    phone: str = Field(min_length=6, max_length=24)
    password: str = Field(min_length=1, max_length=128)


class PasswordInput(BaseModel):
    current: str = Field(min_length=1, max_length=128)
    new: str = Field(min_length=1, max_length=128)


def _guard(services: AppServices, phone: str, ip: str) -> LoginAttemptGuard:
    s = services.settings
    guard = LoginAttemptGuard(s.redis_url, window_seconds=s.login_window_seconds, max_attempts=s.login_max_attempts, lock_seconds=s.login_lock_seconds, namespace="parent")
    decision = guard.check(phone, ip)
    if not decision.allowed:
        raise HTTPException(429, _TOO_MANY, headers={"Retry-After": str(decision.retry_after)})
    return guard


def _enter(gate: PostgresParentGate, services: AppServices, request: Request, response: Response, account: Account) -> dict:
    old = request.cookies.get(COOKIE)
    if old:
        gate.close_session(hash_token(old))
    raw, token_hash = new_session_token()
    session_id = gate.open_session(account, token_hash, describe_user_agent(request.headers.get("user-agent", "")))
    response.set_cookie(COOKIE, raw, max_age=services.settings.session_cookie_max_age_days * 86400, httponly=True,
                        secure=is_protected_env(services.settings.env), samesite="lax", path=PATH)
    return _answer(services, account, session_id)


def _answer(services: AppServices, account: Account, session_id: str) -> dict:
    return {"access_token": access_token(services, account, session_id), "expires_in": services.settings.access_token_minutes * 60,
            "parent": {"full_name": account.full_name, "phone": account.phone}}


@router.post("/activate")
def activate(body: ActivateInput, request: Request, response: Response, services: AppServices = Depends(get_services)):
    _assert_same_origin(request, services)
    phone, ip = phone_of(body.phone) or body.phone, client_ip(request)
    guard = _guard(services, phone, ip)
    refused: Exception
    try:
        with services.platform_db.platform_transaction() as conn:
            gate = PostgresParentGate(conn)
            account = EntryHandler(gate, ParentSecrets(services), datetime.now(timezone.utc)).activate(
                Activate(body.phone, body.code, body.password, body.forget_old))
            guard.success(phone, ip)
            return _enter(gate, services, request, response, account)
    except (CodeRefused, AccountExists) as e:
        refused = e
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    guard.failure(phone, ip)
    if isinstance(refused, AccountExists):          # the code was right: it is not spent, only the password is missing
        raise HTTPException(409, {"code": "ACCOUNT_EXISTS", "message": str(refused)})
    with services.platform_db.platform_transaction() as conn:       # counted in its own transaction: the refusal must not erase it
        PostgresParentGate(conn).count_failure(phone)
    raise HTTPException(401, str(refused))


@router.post("/login")
def login(body: LoginInput, request: Request, response: Response, services: AppServices = Depends(get_services)):
    _assert_same_origin(request, services)
    phone, ip = phone_of(body.phone) or body.phone, client_ip(request)
    guard = _guard(services, phone, ip)
    with services.platform_db.platform_transaction() as conn:
        gate = PostgresParentGate(conn)
        account = EntryHandler(gate, ParentSecrets(services), datetime.now(timezone.utc)).sign_in(SignIn(body.phone, body.password))
        if account is not None:
            guard.success(phone, ip)
            return _enter(gate, services, request, response, account)
    guard.failure(phone, ip)
    raise HTTPException(401, "Numéro ou mot de passe incorrect.")


@router.post("/refresh")
def refresh(request: Request, services: AppServices = Depends(get_services)):
    _assert_same_origin(request, services)
    raw = request.cookies.get(COOKIE)
    if raw:
        with services.platform_db.platform_transaction() as conn:
            session = PostgresParentGate(conn).session(hash_token(raw))
        if session:
            return _answer(services, session.account, session.id)
    raise HTTPException(401, "Reconnectez-vous")


@router.post("/logout", status_code=204)
def logout(request: Request, response: Response, services: AppServices = Depends(get_services)):
    _assert_same_origin(request, services)
    raw = request.cookies.get(COOKIE)
    if raw:
        with services.platform_db.platform_transaction() as conn:
            PostgresParentGate(conn).close_session(hash_token(raw))
    response.delete_cookie(COOKIE, path=PATH)


@router.post("/password")
def change_password(body: PasswordInput, request: Request, response: Response, parent: Parent = Depends(require_parent), services: AppServices = Depends(get_services)):
    _assert_same_origin(request, services)
    phone, ip = parent.account.phone, client_ip(request)
    guard = _guard(services, phone, ip)
    try:
        with services.platform_db.platform_transaction() as conn:
            gate = PostgresParentGate(conn)
            account = EntryHandler(gate, ParentSecrets(services), datetime.now(timezone.utc)).change_password(parent.account, body.current, body.new)
            return _enter(gate, services, request, response, account)
    except ValueError as e:
        guard.failure(phone, ip)
        raise HTTPException(422, str(e)) from e


@router.get("/home")
def home(response: Response, parent: Parent = Depends(require_parent), family: FamilyQueries = Depends(family_of)):
    response.headers["Cache-Control"] = "no-store"
    return {"parent": {"full_name": parent.account.full_name, "phone": parent.account.phone}, "children": family.children()}


@router.get("/children/{student_id}/{part}")
def child(student_id: UUID, part: Literal["news", "payments", "results", "presence", "conduct"], response: Response, family: FamilyQueries = Depends(family_of)):
    response.headers["Cache-Control"] = "no-store"
    try:
        with family.child(str(student_id), school_now().date()) as file:
            return {"items": file.news()} if part == "news" else getattr(file, part)()
    except PermissionError as e:
        raise HTTPException(403, str(e)) from e
    except LookupError as e:
        raise HTTPException(404, str(e)) from e
