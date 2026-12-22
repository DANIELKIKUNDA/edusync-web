"""First-run setup: create the very first Manager Système of an empty installation.

Security model (local closure 2026-10):
  * open only while platform_setup_completion is empty (singleton row = irreversible lock);
  * creation runs under a transaction-scoped advisory lock (pg_advisory_xact_lock, in the adapter) and re-checks inside it, so two concurrent
    requests can never both succeed (the primary key on the singleton is the last line of defence);
  * in dev, only a loopback client may use it without a token; anywhere else (or in staging/production)
    the one-time EDUSYNC_SETUP_TOKEN known only to the operator is mandatory;
  * once closed, every call answers 409 and the page no longer offers the form.
"""
from __future__ import annotations

import hmac
from ipaddress import ip_address

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy.exc import IntegrityError

from edusync.adapters.postgres_first_setup import PostgresFirstSetupDesk
from edusync.bootstrap.dependencies import get_services
from edusync.bootstrap.services import AppServices
from edusync.bootstrap.settings import is_protected_env
from edusync.modules.setup.application.first_manager import (AlreadyInitialised, CreateFirstManager, EmailTaken, ManagerRoleMissing,
                                                              create_first_manager as run_first_manager, setup_completed)
from edusync.shared.infrastructure.security import hash_password

router = APIRouter(tags=["Première installation"])


def _is_loopback(request: Request) -> bool:
    host = request.client.host if request.client else ""
    try:
        return ip_address(host).is_loopback
    except ValueError:
        return host in ("localhost", "testclient")


def _production(services: AppServices) -> bool:
    return is_protected_env(services.settings.env)


def _token_required(services: AppServices, request: Request) -> bool:
    return _production(services) or not _is_loopback(request)


@router.get("/status")
def setup_status(request: Request, services: AppServices = Depends(get_services)):
    with services.platform_db.platform_transaction() as conn:
        completed = setup_completed(PostgresFirstSetupDesk(conn))
    required = _token_required(services, request)
    available = not completed and (not required or bool(services.settings.setup_token))
    return {"setup_required": not completed, "setup_available": available, "token_required": required and not completed}


class FirstManagerInput(BaseModel):
    full_name: str = Field(min_length=3, max_length=160)
    email: str = Field(min_length=5, max_length=320, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    password: str = Field(min_length=12, max_length=512)
    setup_token: str | None = Field(default=None, max_length=512)


@router.post("/first-manager", status_code=201)
def create_first_manager(body: FirstManagerInput, request: Request, services: AppServices = Depends(get_services)):
    if _token_required(services, request):
        expected = services.settings.setup_token
        if not expected:
            raise HTTPException(403, "La première installation se fait par l'opérateur sur ce serveur.")
        if not hmac.compare_digest((body.setup_token or "").encode(), expected.encode()):
            raise HTTPException(403, "Code d'installation invalide.")
    email = body.email.strip().lower()
    try:
        password_hash = hash_password(body.password)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    try:
        with services.platform_db.platform_transaction() as conn:
            run_first_manager(PostgresFirstSetupDesk(conn), CreateFirstManager(email=email, full_name=body.full_name.strip(), password_hash=password_hash))
    except AlreadyInitialised as exc:
        raise HTTPException(409, "EduSync est déjà initialisé. Connectez-vous avec un compte existant.") from exc
    except EmailTaken as exc:
        raise HTTPException(409, "Cette adresse e-mail est déjà utilisée.") from exc
    except ManagerRoleMissing as exc:
        raise HTTPException(503, "Installation incomplète : le rôle Manager Système est absent.") from exc
    except IntegrityError as exc:
        # Concurrent request lost the race on the singleton primary key.
        raise HTTPException(409, "EduSync est déjà initialisé. Connectez-vous avec un compte existant.") from exc
    return {"status": "created", "email": email}
