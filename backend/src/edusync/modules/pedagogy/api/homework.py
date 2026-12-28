"""Homework (owner, 2026-12-28): « l'enseignant note, le parent voit ».

GET  /pedagogy/homework/mine              what the teacher gave these 30 days; « parents »: does somebody read it?
POST /pedagogy/homework                   give homework in one of his courses (Idempotency-Key: written without network, sent once)
POST /pedagogy/homework/{id}/withdraw     take a mistake back
"""
from __future__ import annotations

import json
from datetime import date
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, Field

from edusync.adapters.postgres_checkout_tender import PostgresAuditTrail
from edusync.adapters.postgres_homework import PostgresHomework
from edusync.adapters.postgres_idempotency import PostgresIdempotencyRepository
from edusync.bootstrap.dependencies import AppServices, get_services, require_school_actor
from edusync.modules.pedagogy.application.homework import GiveHomework, HomeworkHandler, HomeworkQueries
from edusync.modules.school_modules.api.guard import require_pedagogy, school_has_module
from edusync.modules.school_modules.domain.catalog import PARENTS
from edusync.shared.application.context import ActorContext
from edusync.shared.application.idempotency import IdempotencyConflict, IdempotencyInProgress, IdempotentExecutor
from edusync.shared.infrastructure.replay import is_replay, made_at
from edusync.shared.infrastructure.school_time import school_now, school_time

router = APIRouter(prefix="/homework", tags=["Devoirs"], dependencies=[Depends(require_pedagogy)])
GIVE = "pedagogy.grades.enter"                           # who gives the marks of a course gives its homework


class HomeworkBody(BaseModel):
    class_id: UUID
    course_code: str = Field(min_length=1, max_length=96)
    body: str = Field(max_length=2000)
    due_on: date


def _teacher(actor: ActorContext = Depends(require_school_actor)) -> ActorContext:
    if GIVE not in actor.permissions:
        raise HTTPException(403, f"Permission requise: {GIVE}")
    return actor


def _once(services: AppServices, actor: ActorContext, key: str | None, operation: str, payload: dict, work) -> dict:
    if len(key or "") > 180:
        raise HTTPException(400, "Idempotency-Key trop longue")
    with services.tenant_db.tenant_transaction(school_id=actor.school_id, user_id=actor.user_id) as conn:
        handler = HomeworkHandler(PostgresHomework(conn, actor.school_id, actor.membership_id), PostgresAuditTrail(conn, actor))
        try:
            if not key:
                return work(handler)
            return IdempotentExecutor(PostgresIdempotencyRepository(conn)).execute(
                scope_key=str(actor.school_id), idempotency_key=key, operation=operation, payload=payload, school_id=str(actor.school_id),
                actor_user_id=str(actor.user_id), action=lambda: (201, work(handler))).body
        except PermissionError as e:
            raise HTTPException(403, str(e)) from e
        except LookupError as e:
            raise HTTPException(404, str(e)) from e
        except (IdempotencyConflict, IdempotencyInProgress) as e:
            raise HTTPException(409, str(e)) from e
        except ValueError as e:
            raise HTTPException(422, str(e)) from e


@router.get("/mine")
def mine(actor: ActorContext = Depends(_teacher), services: AppServices = Depends(get_services)):
    read = school_has_module(services, actor.school_id, PARENTS)
    with services.tenant_db.tenant_transaction(school_id=actor.school_id, user_id=actor.user_id) as conn:
        return {**HomeworkQueries(PostgresHomework(conn, actor.school_id, actor.membership_id), school_now().date()).mine(), "parents": read}


@router.post("", status_code=201)
def give(body: HomeworkBody, idempotency_key: str | None = Header(None, alias="Idempotency-Key"), actor: ActorContext = Depends(_teacher),
         services: AppServices = Depends(get_services)):
    now = school_now()
    given = min(school_time(made_at()), now) if is_replay() and made_at() else now       # written without network: the day it was written
    command = GiveHomework(str(body.class_id), body.course_code, body.body, given.date(), body.due_on)
    return _once(services, actor, idempotency_key, "HOMEWORK_GIVE", json.loads(body.model_dump_json()), lambda h: h.give(command))


@router.post("/{homework_id}/withdraw", status_code=201)
def withdraw(homework_id: UUID, idempotency_key: str | None = Header(None, alias="Idempotency-Key"), actor: ActorContext = Depends(_teacher),
             services: AppServices = Depends(get_services)):
    return _once(services, actor, idempotency_key, "HOMEWORK_WITHDRAW", {"id": str(homework_id)}, lambda h: h.withdraw(str(homework_id)))
