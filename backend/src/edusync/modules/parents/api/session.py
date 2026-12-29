"""Who the parent is, read again at every request: account, session and links. A staff token never enters here, and the
token of a parent (its own scope, its own accounts) never enters a staff route."""
from __future__ import annotations

import hashlib
import hmac
from contextlib import contextmanager
from dataclasses import dataclass
from uuid import UUID

from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from edusync.adapters.postgres_family_read_model import PostgresFamilyReadModel
from edusync.adapters.postgres_parent_gate import PostgresParentGate
from edusync.adapters.postgres_receipts import PlatformCashiers
from edusync.bootstrap.dependencies import _claims, get_services
from edusync.bootstrap.services import AppServices
from edusync.modules.parents.application.family import FamilyQueries
from edusync.modules.parents.ports.gate import Account, Link
from edusync.shared.infrastructure.security import create_access_token, hash_password, verify_password

SCOPE = "parent"
_NOBODY = hash_password("personne-ne-connait-ce-mot")      # same time spent whether the phone has an account or not
_bearer = HTTPBearer(auto_error=False)


class ParentSecrets:
    def __init__(self, services: AppServices):
        self.key = services.settings.jwt_secret.encode()

    def fingerprint(self, phone: str, code: str) -> str:
        return hmac.new(self.key, f"parent-code:{phone}:{code}".encode(), hashlib.sha256).hexdigest()

    def hash(self, password: str) -> str:
        return hash_password(password, minimum=8)

    def matches(self, password: str, encoded: str | None) -> bool:
        return verify_password(password, encoded or _NOBODY) and encoded is not None


@dataclass(frozen=True, slots=True)
class Parent:
    session_id: str
    account: Account
    links: list[Link]


def access_token(services: AppServices, account: Account, session_id: str) -> str:
    s = services.settings
    return create_access_token(subject=account.id, secret=s.jwt_secret, issuer=s.jwt_issuer, audience=s.jwt_audience, minutes=s.access_token_minutes,
                               claims={"scope": SCOPE, "sid": session_id})


def require_parent(credentials: HTTPAuthorizationCredentials | None = Depends(_bearer), services: AppServices = Depends(get_services)) -> Parent:
    claims = _claims(credentials, services)
    if claims.get("scope") != SCOPE:
        raise HTTPException(403, "Espace réservé aux parents")
    try:
        session_id = str(UUID(str(claims["sid"])))
    except (KeyError, ValueError) as e:
        raise HTTPException(401, "Reconnectez-vous") from e
    with services.platform_db.platform_transaction() as conn:
        gate = PostgresParentGate(conn)
        session = gate.session_by_id(session_id)
        if session is None or session.account.id != str(claims.get("sub")):
            raise HTTPException(401, "Reconnectez-vous")
        return Parent(session.id, session.account, gate.links(session.account.id))


def family_of(parent: Parent = Depends(require_parent), services: AppServices = Depends(get_services)) -> FamilyQueries:
    @contextmanager
    def open_school(school_id: str):
        with services.tenant_db.tenant_transaction(school_id=UUID(school_id)) as conn:
            yield PostgresFamilyReadModel(conn, school_id, PlatformCashiers(services.platform_db))
    return FamilyQueries(parent.links, open_school)


def client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"
