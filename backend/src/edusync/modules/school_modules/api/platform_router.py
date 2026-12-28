"""Platform — modules of a school (V2 lot 0, owner 2026-11-22).

GET  /platform/schools/{id}/modules                      platform.school_modules.read
POST /platform/schools/{id}/modules/{code}/activate      platform.school_modules.manage + recent code (step-up)
POST /platform/schools/{id}/modules/{code}/withdraw      idem
Each change: motif required, Idempotency-Key, audit record. No payment involved (subscriptions paused).
"""
from __future__ import annotations

from dataclasses import replace
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, Header, HTTPException, Response
from pydantic import BaseModel, Field

from edusync.adapters.postgres_idempotency import PostgresIdempotencyRepository
from edusync.adapters.postgres_repositories import PostgresAuditRepository
from edusync.adapters.postgres_school_modules import PostgresSchoolModules
from edusync.bootstrap.dependencies import get_services, require_platform_actor, require_recent_mfa
from edusync.bootstrap.services import AppServices
from edusync.modules.school_modules.application.service import SchoolModulesQueries, SwitchModuleHandler
from edusync.modules.school_modules.domain.catalog import ModuleRuleError
from edusync.shared.application.context import ActorContext
from edusync.shared.application.errors import NotFound
from edusync.shared.application.idempotency import IdempotentExecutor
from edusync.shared.domain.concurrency import IdempotencyConflict, IdempotencyInProgress

router = APIRouter(tags=["Plateforme EduSync — modules des écoles"])
READ, MANAGE = "platform.school_modules.read", "platform.school_modules.manage"


class ModuleChange(BaseModel):
    reason: str = Field(min_length=5, max_length=500)


def _key(value: str | None) -> str:
    key = (value or "").strip()
    if not key:
        raise HTTPException(400, "En-tête Idempotency-Key obligatoire pour cette mutation")
    if len(key) > 180:
        raise HTTPException(400, "Idempotency-Key trop longue")
    return key


def _found(read):
    try:
        return read()
    except NotFound as exc:
        raise HTTPException(404, str(exc)) from exc


@router.get("/schools/{school_id}/modules")
def list_school_modules(school_id: UUID, actor: ActorContext = Depends(require_platform_actor), services: AppServices = Depends(get_services)):
    actor.require(READ)
    with services.platform_db.platform_transaction() as conn:
        reads = SchoolModulesQueries(PostgresSchoolModules(conn))
        school = _found(lambda: reads.school(school_id))
        return {"school": {"id": str(school["id"]), "code": school["code"], "name": school["name"], "status": school["status"]},
                "formula": reads.formula(school_id), "modules": reads.modules(school_id), "can_manage": MANAGE in actor.permissions or actor.is_platform_admin}


def _change(kind: str, school_id: UUID, code: str, body: ModuleChange, response: Response, idempotency_key: str | None,
            actor: ActorContext, services: AppServices):
    key = _key(idempotency_key)
    actor.require(MANAGE)
    require_recent_mfa(services, actor, MANAGE)
    code = code.strip().upper()
    request_actor = replace(actor, correlation_id=uuid4(), idempotency_key=key)
    payload = {"school_id": str(school_id), "module": code, "kind": kind, "reason": body.reason}
    try:
        with services.platform_db.platform_transaction() as conn:
            idem = IdempotentExecutor(PostgresIdempotencyRepository(conn))

            def action():
                handler = SwitchModuleHandler(PostgresSchoolModules(conn), PostgresAuditRepository(conn), request_actor)
                return 200, handler.switch(school_id, code, body.reason, on=kind == "activate")

            result = idem.execute(scope_key="platform", idempotency_key=key, operation=f"PLATFORM_SCHOOL_MODULE_{kind.upper()}",
                                  payload=payload, school_id=None, actor_user_id=str(actor.user_id), action=action)
        response.headers["Idempotent-Replayed"] = "true" if result.replayed else "false"
        return result.body
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    except (ModuleRuleError, IdempotencyConflict) as exc:
        raise HTTPException(409, str(exc)) from exc
    except IdempotencyInProgress as exc:
        raise HTTPException(409, str(exc), headers={"Retry-After": "1"}) from exc


@router.post("/schools/{school_id}/modules/{code}/activate")
def activate_school_module(school_id: UUID, code: str, body: ModuleChange, response: Response,
                           idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
                           actor: ActorContext = Depends(require_platform_actor), services: AppServices = Depends(get_services)):
    return _change("activate", school_id, code, body, response, idempotency_key, actor, services)


@router.post("/schools/{school_id}/modules/{code}/withdraw")
def withdraw_school_module(school_id: UUID, code: str, body: ModuleChange, response: Response,
                           idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
                           actor: ActorContext = Depends(require_platform_actor), services: AppServices = Depends(get_services)):
    return _change("withdraw", school_id, code, body, response, idempotency_key, actor, services)
