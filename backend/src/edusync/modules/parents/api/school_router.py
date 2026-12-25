"""Portail parents, the school's side (owner, 2026-12-25).

GET  /parents/classes                          the classes, and how many parents entered
GET  /parents/classes/{id}                     its pupils: parent, phone, access
POST /parents/classes/{id}/codes               new codes → the papers to print (the codes are shown this once, never kept)
POST /parents/classes/{id}/guardians/{g}/withdraw   the parent no longer enters
GET|PUT /parents/settings                      what the parents see
"""
from __future__ import annotations

import base64
from dataclasses import asdict
from datetime import datetime, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field

from edusync.adapters.postgres_checkout_tender import PostgresAuditTrail
from edusync.adapters.postgres_parent_register import PostgresParentRegister
from edusync.bootstrap.dependencies import get_services
from edusync.bootstrap.services import AppServices
from edusync.modules.documents.application.letterhead import load_school_identity
from edusync.modules.parents.api.session import ParentSecrets
from edusync.modules.parents.application.code_papers import papers_pdf
from edusync.modules.parents.application.school import CONFIGURE, MANAGE, AccessHandler, AccessQueries, HandOver
from edusync.modules.parents.domain.opening import Opening
from edusync.modules.school_modules.api.guard import require_parents
from edusync.shared.application.context import ActorContext

router = APIRouter(tags=["Portail parents — école"])


class CodesInput(BaseModel):
    student_ids: list[UUID] = Field(min_length=1, max_length=200)


class SettingsInput(BaseModel):
    payments: bool
    bulletins: bool
    attendance: bool
    conduct: bool
    bulletin_rule: str = Field(max_length=12)


def _need(actor: ActorContext, *rights: str) -> None:
    if not actor.permissions & set(rights):
        raise HTTPException(403, f"Permission requise: {rights[0]}")


def _work(services: AppServices, actor: ActorContext, work):
    with services.tenant_db.tenant_transaction(school_id=actor.school_id, user_id=actor.user_id) as conn:
        try:
            return work(conn, PostgresParentRegister(conn, actor.school_id, actor.user_id))
        except PermissionError as e:
            raise HTTPException(403, str(e)) from e
        except LookupError as e:
            raise HTTPException(404, str(e)) from e
        except ValueError as e:
            raise HTTPException(422, str(e)) from e


def _handler(services, actor, conn, register) -> AccessHandler:
    return AccessHandler(register, actor.scopes_for(MANAGE), PostgresAuditTrail(conn, actor), ParentSecrets(services).fingerprint, datetime.now(timezone.utc))


@router.get("/classes")
def classes(actor: ActorContext = Depends(require_parents), services: AppServices = Depends(get_services)):
    _need(actor, MANAGE)
    return {"items": _work(services, actor, lambda conn, r: AccessQueries(r, actor.scopes_for(MANAGE)).classes()), "can_configure": CONFIGURE in actor.permissions}


@router.get("/classes/{class_id}")
def pupils(class_id: UUID, actor: ActorContext = Depends(require_parents), services: AppServices = Depends(get_services)):
    _need(actor, MANAGE)
    return {"items": _work(services, actor, lambda conn, r: AccessQueries(r, actor.scopes_for(MANAGE)).pupils(str(class_id)))}


@router.post("/classes/{class_id}/codes")
def codes(class_id: UUID, body: CodesInput, response: Response, actor: ActorContext = Depends(require_parents), services: AppServices = Depends(get_services)):
    _need(actor, MANAGE)

    def work(conn, register):
        out = _handler(services, actor, conn, register).hand_over(HandOver(str(class_id), tuple(str(s) for s in body.student_ids)))
        return out, load_school_identity(conn, actor.school_id).get("name") or "École"
    out, school = _work(services, actor, work)
    response.headers["Cache-Control"] = "no-store"
    pdf = papers_pdf(school=school, app_url=services.settings.public_app_url, papers=out["papers"])
    return {**out, "pdf": base64.b64encode(pdf).decode()}


@router.post("/classes/{class_id}/guardians/{guardian_id}/withdraw", status_code=204)
def withdraw(class_id: UUID, guardian_id: UUID, actor: ActorContext = Depends(require_parents), services: AppServices = Depends(get_services)):
    _need(actor, MANAGE)
    _work(services, actor, lambda conn, r: _handler(services, actor, conn, r).withdraw(str(class_id), str(guardian_id)))


@router.get("/settings")
def settings(actor: ActorContext = Depends(require_parents), services: AppServices = Depends(get_services)):
    _need(actor, CONFIGURE, MANAGE)
    return {**asdict(_work(services, actor, lambda conn, r: r.opening())), "can_configure": CONFIGURE in actor.permissions}


@router.put("/settings", status_code=204)
def save_settings(body: SettingsInput, actor: ActorContext = Depends(require_parents), services: AppServices = Depends(get_services)):
    _need(actor, CONFIGURE)
    _work(services, actor, lambda conn, r: _handler(services, actor, conn, r).open(str(actor.school_id), Opening(**body.model_dump())))
