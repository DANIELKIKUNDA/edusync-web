"""The space of an organisation, read only.

GET /organisation/me             who I am here and what the policy lets me see
GET /organisation/schools[?q]    the schools of my organisation (never a figure here), with what may be seen in each
GET /organisation/schools/{id}   one of them; the identifier of another school answers 404
GET /organisation/figures[.pdf]               the dashboard: every school added up by section, level, option and school
GET /organisation/schools/{id}/figures[.pdf]  the same for one school, down to its classes
"""
from __future__ import annotations

from collections.abc import Iterator
from uuid import UUID

from fastapi import APIRouter, Depends, Response

from edusync.adapters.documents.organisation_figures import figures_pdf
from edusync.adapters.organisation_figures_read_model import PostgresSchoolCounts
from edusync.adapters.organisation_read_model import PostgresPortfolio
from edusync.bootstrap.dependencies import get_services
from edusync.bootstrap.services import AppServices
from edusync.modules.organisations.api.session import require_organisation_actor
from edusync.modules.organisations.application.figures import FigureQueries
from edusync.modules.organisations.application.queries import SpaceQueries
from edusync.modules.organisations.domain.members import OrganisationActor

router = APIRouter(tags=["Espace de l’organisation"])


def _space(actor: OrganisationActor = Depends(require_organisation_actor), services: AppServices = Depends(get_services)) -> Iterator[SpaceQueries]:
    with services.platform_db.platform_transaction() as conn:
        yield SpaceQueries(PostgresPortfolio(conn), actor)


def _figures(actor: OrganisationActor = Depends(require_organisation_actor), services: AppServices = Depends(get_services)) -> Iterator[FigureQueries]:
    with services.platform_db.platform_transaction() as conn:
        yield FigureQueries(PostgresPortfolio(conn), PostgresSchoolCounts(services.tenant_db), actor)


def _paper(content: dict) -> Response:
    return Response(figures_pdf(content), media_type="application/pdf", headers={"Content-Disposition": 'inline; filename="Effectifs.pdf"', "Cache-Control": "no-store"})


@router.get("/me")
def me(space: SpaceQueries = Depends(_space)):
    return space.me()


@router.get("/schools")
def my_schools(q: str | None = None, space: SpaceQueries = Depends(_space)):
    return {"items": space.schools(q)}


@router.get("/schools/{school_id}")
def my_school(school_id: UUID, space: SpaceQueries = Depends(_space)):
    return space.school(school_id)


@router.get("/figures")
def figures(read: FigureQueries = Depends(_figures)):
    return read.whole()


@router.get("/figures.pdf")
def figures_on_paper(read: FigureQueries = Depends(_figures)):
    return _paper(read.whole())


@router.get("/schools/{school_id}/figures")
def school_figures(school_id: UUID, read: FigureQueries = Depends(_figures)):
    return read.school(school_id)


@router.get("/schools/{school_id}/figures.pdf")
def school_figures_on_paper(school_id: UUID, read: FigureQueries = Depends(_figures)):
    return _paper(read.school(school_id))
