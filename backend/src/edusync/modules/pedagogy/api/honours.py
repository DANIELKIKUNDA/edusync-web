"""Palmarès and best pupils, one section at a time (owner, 2026-12-27). The direction of the section only; nothing is written.

GET /pedagogy/honours/sections                              the sections this person directs, and their columns
GET /pedagogy/honours/section?section_code&column           the best pupils and the counts, on the screen
GET /pedagogy/honours/palmares.pdf?section_code&column      the synthesis, then every class with all its pupils
GET /pedagogy/honours/best.pdf?section_code&column          the tableau d'honneur"""
from __future__ import annotations

from collections.abc import Callable
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response

from edusync.adapters.documents import honours_pdf as hp
from edusync.adapters.pedagogy_honours_read_model import PostgresHonoursReader
from edusync.adapters.postgres_cash_sessions import PlatformUserNames
from edusync.adapters.postgres_school_identity import load_school_identity
from edusync.adapters.postgres_school_profile import PostgresSchoolProfile
from edusync.bootstrap.dependencies import get_services, require_school_actor
from edusync.bootstrap.services import AppServices
from edusync.modules.pedagogy.api.bulletins import ascii_name
from edusync.modules.pedagogy.api.calendar import active_year
from edusync.modules.pedagogy.api.proclamations import directed_section, readable_sections, signatory
from edusync.modules.pedagogy.application.honours import HonoursQueries, shown
from edusync.modules.pedagogy.domain import honours as hn
from edusync.modules.pedagogy.domain import results as rs
from edusync.modules.school_modules.api.guard import require_pedagogy
from edusync.shared.application.context import ActorContext
from edusync.shared.infrastructure.school_time import school_now

router = APIRouter(tags=["Pédagogie (V2) — palmarès et meilleurs élèves"], dependencies=[Depends(require_pedagogy)])
SECTION = Query(min_length=1, max_length=32)
COLUMN = Query(default=hn.YEAR, max_length=8)


def _in_school(services: AppServices, actor: ActorContext):
    return services.tenant_db.tenant_transaction(school_id=actor.school_id, user_id=actor.user_id)


def _queries(conn, services: AppServices, actor: ActorContext) -> HonoursQueries:
    return HonoursQueries(PostgresHonoursReader(conn, actor.school_id), PlatformUserNames(services.platform_db), active_year(conn, actor), school_now().date())


@router.get("/honours/sections")
def sections(actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services)):
    allowed = readable_sections(actor)
    with _in_school(services, actor) as conn:
        return {"items": _queries(conn, services, actor).sections(allowed)}


@router.get("/honours/section")
def section(section_code: str = SECTION, column: str = COLUMN, actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services)):
    code = directed_section(actor, section_code)
    with _in_school(services, actor) as conn:
        queries = _queries(conn, services, actor)
        return shown(queries.section(code, column.strip().upper()), queries.year["label"])


Draw = Callable[[dict, hn.Section, str, str, date], bytes]


def _paper(services: AppServices, actor: ActorContext, section_code: str, column: str, draw: Draw, name: str, usable: Callable[[hn.Section], bool]) -> Response:
    code = directed_section(actor, section_code)
    with _in_school(services, actor) as conn:
        queries = _queries(conn, services, actor)
        found = queries.section(code, column.strip().upper())
        if not usable(found):
            raise HTTPException(409, "Rien à imprimer encore : proclamez d’abord les résultats d’une classe de cette section." if found.marked else "Le document de la maternelle se prépare à la fin de l’année.")
        school = {**load_school_identity(conn, actor.school_id), **PostgresSchoolProfile(conn).bulletin_identity(actor.school_id)}
        signed = signatory(conn, services, actor)
    file = ascii_name(f"{name}-{found.label}-{rs.LABELS[found.column]}-{queries.year['label']}")
    return Response(draw(school, found, queries.year["label"], signed, queries.today), media_type="application/pdf", headers={"Content-Disposition": f'inline; filename="{file}.pdf"'})


@router.get("/honours/palmares.pdf")
def palmares(section_code: str = SECTION, column: str = COLUMN, actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services)):
    return _paper(services, actor, section_code, column, hp.palmares_pdf, "palmares", lambda s: bool(s.ready))


@router.get("/honours/best.pdf")
def best(section_code: str = SECTION, column: str = COLUMN, actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services)):
    return _paper(services, actor, section_code, column, hp.honour_roll_pdf, "tableau-honneur", lambda s: bool(s.best()))
