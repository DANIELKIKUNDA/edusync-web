"""Agent finance (owner, 2026-12-23): « À faire aujourd'hui », the families to contact first, and what they answered."""
from __future__ import annotations

import json
from datetime import date
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, Field

from edusync.adapters.postgres_checkout_tender import PostgresAuditTrail
from edusync.adapters.postgres_finance_agent import PostgresAgentFacts, PostgresFamilyAnswers
from edusync.adapters.postgres_idempotency import PostgresIdempotencyRepository
from edusync.bootstrap.dependencies import AppServices, get_services, require_school_actor
from edusync.modules.finance_agent.application.commands import RecordAnswer, RecordAnswerHandler
from edusync.modules.finance_agent.application.queries import RECORD, SEE, AgentQueries
from edusync.shared.application.context import ActorContext
from edusync.shared.application.idempotency import IdempotencyConflict, IdempotencyInProgress, IdempotentExecutor
from edusync.shared.infrastructure.replay import is_replay, made_at
from edusync.shared.infrastructure.school_time import school_now, school_time

router = APIRouter(tags=["Agent finance"])


def need(actor: ActorContext, right: str) -> None:
    try:
        actor.require(right)
    except PermissionError as e:
        raise HTTPException(403, str(e)) from e


def _queries(conn, actor: ActorContext) -> AgentQueries:
    return AgentQueries(PostgresAgentFacts(conn, actor), actor.permissions, actor.user_id)


@router.get("/today")
def today(actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services)):
    """Every member may ask: each line needs its own right, so a person without any gets an empty list."""
    with services.tenant_db.tenant_transaction(school_id=actor.school_id, user_id=actor.user_id) as conn:
        return _queries(conn, actor).today(school_now())


@router.get("/families")
def families(actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services)):
    need(actor, "finance.recovery.monthly.read"); need(actor, SEE)
    with services.tenant_db.tenant_transaction(school_id=actor.school_id, user_id=actor.user_id) as conn:
        return _queries(conn, actor).families(school_now())


class AnswerBody(BaseModel):
    family_id: UUID
    outcome: str = Field(pattern="^(PROMISE|UNREACHABLE|DISPUTE)$")
    promised_on: date | None = None
    note: str | None = Field(default=None, max_length=300)


@router.post("/contacts", status_code=201)
def record_answer(body: AnswerBody, idempotency_key: str | None = Header(None, alias="Idempotency-Key"),
                  actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services)):
    need(actor, RECORD); need(actor, SEE)
    key = (idempotency_key or "").strip()
    if len(key) > 180:
        raise HTTPException(400, "Idempotency-Key trop longue")
    now, noted = school_now(), school_time(made_at()) if is_replay() else None
    command = RecordAnswer(body.family_id, body.outcome, body.promised_on, body.note, min(noted, now) if noted else now)
    with services.tenant_db.tenant_transaction(school_id=actor.school_id, user_id=actor.user_id) as conn:
        handler = RecordAnswerHandler(PostgresAgentFacts(conn, actor), PostgresFamilyAnswers(conn, actor), PostgresAuditTrail(conn, actor))
        try:
            if not key:
                return handler(command)
            return IdempotentExecutor(PostgresIdempotencyRepository(conn)).execute(
                scope_key=str(actor.school_id), idempotency_key=key, operation="FINANCE_FAMILY_ANSWER", payload=json.loads(body.model_dump_json()),
                school_id=str(actor.school_id), actor_user_id=str(actor.user_id), action=lambda: (201, handler(command))).body
        except LookupError as e:
            raise HTTPException(404, str(e)) from e
        except (IdempotencyConflict, IdempotencyInProgress) as e:
            raise HTTPException(409, str(e)) from e
        except ValueError as e:
            raise HTTPException(422, str(e)) from e
