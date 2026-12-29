"""Platform — the schools that ask to open their space.

GET  /platform/school-openings[?status]         platform.schools.read
POST /platform/school-openings/{id}/accept      platform.schools.create + platform.school_admin.bootstrap + recent code
POST /platform/school-openings/{id}/refuse      platform.schools.create + recent code
Each decision: Idempotency-Key and audit record.
"""
from __future__ import annotations

from dataclasses import replace
from typing import Any
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, Header, HTTPException, Response
from pydantic import BaseModel, Field
from sqlalchemy.exc import IntegrityError

from edusync.adapters.postgres_idempotency import PostgresIdempotencyRepository
from edusync.adapters.postgres_school_openings import decision_handler
from edusync.adapters.school_openings_read_model import PostgresOpeningDirectory
from edusync.bootstrap.dependencies import get_services, require_platform_actor, require_recent_mfa
from edusync.bootstrap.services import AppServices
from edusync.modules.school_openings.application.queries import OpeningQueries
from edusync.shared.application.context import ActorContext
from edusync.shared.application.idempotency import IdempotentExecutor
from edusync.shared.domain.concurrency import IdempotencyConflict, IdempotencyInProgress

router = APIRouter(tags=["Plateforme EduSync — demandes d’écoles"])
READ, CREATE, BOOTSTRAP = "platform.schools.read", "platform.schools.create", "platform.school_admin.bootstrap"


class ReasonIn(BaseModel):
    reason: str = Field(max_length=500)


class Decision:
    """One decision: the rights, the recent code, the key, one transaction."""
    def __init__(self, response: Response, idempotency_key: str | None = Header(None, alias="Idempotency-Key"),
                 actor: ActorContext = Depends(require_platform_actor), services: AppServices = Depends(get_services)):
        self.response, self.services = response, services
        self.key = (idempotency_key or "").strip()
        if not 1 <= len(self.key) <= 180:
            raise HTTPException(400, "En-tête Idempotency-Key obligatoire pour cette modification")
        actor.require(CREATE)
        require_recent_mfa(services, actor, CREATE)
        self.actor = replace(actor, correlation_id=uuid4(), idempotency_key=self.key)

    def run(self, operation: str, payload: dict[str, Any], act) -> dict[str, Any]:
        try:
            with self.services.platform_db.platform_transaction() as conn:
                result = IdempotentExecutor(PostgresIdempotencyRepository(conn)).execute(
                    scope_key="platform", idempotency_key=self.key, operation=f"PLATFORM_SCHOOL_OPENING_{operation}", payload=payload, school_id=None,
                    actor_user_id=str(self.actor.user_id), action=lambda: (200, act(decision_handler(conn, self.services.settings, self.actor))))
        except IdempotencyInProgress as exc:
            raise HTTPException(409, str(exc), headers={"Retry-After": "1"}) from exc
        except IdempotencyConflict as exc:
            raise HTTPException(409, str(exc)) from exc
        except IntegrityError as exc:
            raise HTTPException(409, "Une autre personne vient de faire la même chose : rechargez la page.") from exc
        self.response.headers["Cache-Control"] = "no-store"
        return result.body


@router.get("/school-openings")
def list_openings(status: str = "WAITING", actor: ActorContext = Depends(require_platform_actor), services: AppServices = Depends(get_services)):
    actor.require(READ)
    with services.platform_db.platform_transaction() as conn:
        return {**OpeningQueries(PostgresOpeningDirectory(conn)).list(actor.user_id, status), "can_decide": {CREATE, BOOTSTRAP} <= actor.permissions}


@router.post("/school-openings/{opening_id}/accept")
def accept(opening_id: UUID, decision: Decision = Depends()):
    decision.actor.require(BOOTSTRAP)
    shown_once: dict[str, str | None] = {}          # the temporary password lives in this request only: never stored, never audited

    def act(handler):
        f = handler.accept(opening_id)
        shown_once["temporary_password"] = f.temporary_password
        return {"school_id": str(f.school_id), "code": f.code, "name": f.name, "account": f.account, "invitation_sent": f.invitation_sent}
    body = decision.run("ACCEPT", {"id": str(opening_id)}, act)
    return {**body, "temporary_password": shown_once.get("temporary_password")}


@router.post("/school-openings/{opening_id}/refuse")
def refuse(opening_id: UUID, body: ReasonIn, decision: Decision = Depends()):
    def act(handler):
        return {"done": True, "told": handler.refuse(opening_id, body.reason)}
    return decision.run("REFUSE", {"id": str(opening_id), "reason": body.reason}, act)
