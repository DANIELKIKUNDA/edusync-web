"""Who is reading for an organisation, asked again at every request: the account, the session, the membership, the
organisation and its policy. The identifier in the token says where the person wants to be, never what they may see."""
from __future__ import annotations

from uuid import UUID

from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from edusync.adapters.organisation_read_model import organisation_access
from edusync.adapters.postgres_repositories import PostgresUserRepository
from edusync.bootstrap.dependencies import SPACE_WITHDRAWN, _assert_device_session_live, _claims, get_services
from edusync.bootstrap.services import AppServices
from edusync.modules.organisations.domain.members import OrganisationActor

_bearer = HTTPBearer(auto_error=False)


def current_session(credentials: HTTPAuthorizationCredentials | None = Depends(_bearer), services: AppServices = Depends(get_services)) -> str:
    """The session of this phone. Only after `require_organisation_actor`, which checks that it is alive."""
    return str(_claims(credentials, services)["sid"])


def require_organisation_actor(credentials: HTTPAuthorizationCredentials | None = Depends(_bearer), services: AppServices = Depends(get_services)) -> OrganisationActor:
    claims = _claims(credentials, services)
    if claims.get("scope") != "organisation":
        raise HTTPException(403, "Espace réservé aux organisations")
    try:
        user_id, organisation_id = UUID(str(claims["sub"])), UUID(str(claims["organisation_id"]))
    except (KeyError, ValueError) as exc:
        raise HTTPException(401, "Reconnectez-vous") from exc
    with services.platform_db.platform_transaction() as conn:
        user = PostgresUserRepository(conn).get(user_id)
        if user is None or not user.active or int(claims.get("user_version", 0)) != user.version:
            raise HTTPException(401, "Reconnectez-vous")
        actor = organisation_access(conn).actor(organisation_id, user_id)
        if actor is None:
            raise HTTPException(403, "Cette organisation ne vous est plus ouverte.", headers=SPACE_WITHDRAWN)
        _assert_device_session_live(conn, claims, user_id)
    return actor
