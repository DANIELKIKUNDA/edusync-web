"""The space of an organisation, read only.

GET /organisation/me             who I am here and what the policy lets me see
GET /organisation/schools[?q]    the schools of my organisation (never a figure here), with what may be seen in each
GET /organisation/schools/{id}   one of them; the identifier of another school answers 404
"""
from __future__ import annotations

from collections.abc import Iterator
from uuid import UUID

from fastapi import APIRouter, Depends

from edusync.adapters.organisation_read_model import PostgresPortfolio
from edusync.bootstrap.dependencies import get_services
from edusync.bootstrap.services import AppServices
from edusync.modules.organisations.api.session import require_organisation_actor
from edusync.modules.organisations.application.queries import SpaceQueries
from edusync.modules.organisations.domain.members import OrganisationActor

router = APIRouter(tags=["Espace de l’organisation"])


def _space(actor: OrganisationActor = Depends(require_organisation_actor), services: AppServices = Depends(get_services)) -> Iterator[SpaceQueries]:
    with services.platform_db.platform_transaction() as conn:
        yield SpaceQueries(PostgresPortfolio(conn), actor)


@router.get("/me")
def me(space: SpaceQueries = Depends(_space)):
    return space.me()


@router.get("/schools")
def my_schools(q: str | None = None, space: SpaceQueries = Depends(_space)):
    return {"items": space.schools(q)}


@router.get("/schools/{school_id}")
def my_school(school_id: UUID, space: SpaceQueries = Depends(_space)):
    return space.school(school_id)
