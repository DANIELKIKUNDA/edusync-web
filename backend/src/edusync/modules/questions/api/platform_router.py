"""Platform — the training of the question engine. Right: platform.questions.train; each change: recent code, Idempotency-Key, audit.

GET  /platform/questions                    what waits, what is taught
POST /platform/questions/try                what the engine would understand (nothing is kept)
POST /platform/questions/lessons            teach
POST /platform/questions/lessons/{id}/withdraw
POST /platform/questions/{id}/set-aside
"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import asdict, replace
from typing import Any
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, Field

from edusync.adapters.postgres_idempotency import PostgresIdempotencyRepository
from edusync.adapters.postgres_question_training import PostgresNotebook, PostgresNotebookReads
from edusync.adapters.postgres_repositories import PostgresAuditRepository
from edusync.bootstrap.dependencies import get_services, require_platform_actor, require_recent_mfa
from edusync.bootstrap.services import AppServices
from edusync.modules.questions.application.training import Lesson, TrainHandler, TrainingQueries
from edusync.shared.application.context import ActorContext
from edusync.shared.application.idempotency import IdempotentExecutor
from edusync.shared.domain.concurrency import IdempotencyConflict, IdempotencyInProgress

router = APIRouter(tags=["Plateforme EduSync — moteur de questions"])
TRAIN = "platform.questions.train"


class LessonIn(BaseModel):
    said: str = Field(max_length=200)
    means: str = Field(default="", max_length=200)
    whole: bool = False

    def wanted(self) -> Lesson:
        return Lesson(self.said, self.means, self.whole)


class TryIn(LessonIn):
    sentence: str = Field(min_length=1, max_length=400)


class TeachIn(LessonIn):
    heard_id: UUID | None = None


def _reads(actor: ActorContext = Depends(require_platform_actor), services: AppServices = Depends(get_services)):
    actor.require(TRAIN)
    with services.platform_db.platform_transaction() as conn:
        yield TrainingQueries(PostgresNotebookReads(conn))


class Change:
    def __init__(self, idempotency_key: str | None = Header(None, alias="Idempotency-Key"), actor: ActorContext = Depends(require_platform_actor), services: AppServices = Depends(get_services)):
        self.services, self.key = services, (idempotency_key or "").strip()
        if not 1 <= len(self.key) <= 180:
            raise HTTPException(400, "En-tête Idempotency-Key obligatoire pour cette modification")
        actor.require(TRAIN)
        require_recent_mfa(services, actor, TRAIN)
        self.actor = replace(actor, correlation_id=uuid4(), idempotency_key=self.key)

    def run(self, operation: str, payload: dict[str, Any], act: Callable[[TrainHandler], dict[str, Any] | None]) -> dict[str, Any]:
        try:
            with self.services.platform_db.platform_transaction() as conn:
                handler = TrainHandler(PostgresNotebook(conn), PostgresAuditRepository(conn), self.actor)
                return IdempotentExecutor(PostgresIdempotencyRepository(conn)).execute(
                    scope_key="platform", idempotency_key=self.key, operation=f"PLATFORM_QUESTION_{operation}", payload=payload, school_id=None,
                    actor_user_id=str(self.actor.user_id), action=lambda: (200, act(handler) or {"done": True})).body
        except IdempotencyInProgress as exc:
            raise HTTPException(409, str(exc), headers={"Retry-After": "1"}) from exc
        except IdempotencyConflict as exc:
            raise HTTPException(409, str(exc)) from exc


@router.get("/questions")
def training_page(queries: TrainingQueries = Depends(_reads)):
    return queries.page()


@router.post("/questions/try")
def try_lesson(body: TryIn, queries: TrainingQueries = Depends(_reads)):
    return asdict(queries.try_lesson(body.wanted(), body.sentence))


@router.post("/questions/lessons")
def teach(body: TeachIn, change: Change = Depends()):
    return change.run("TEACH", body.model_dump(mode="json"), lambda h: {"id": str(h.teach(body.wanted(), body.heard_id))})


@router.post("/questions/lessons/{saying_id}/withdraw")
def withdraw(saying_id: UUID, change: Change = Depends()):
    return change.run("WITHDRAW", {"id": str(saying_id)}, lambda h: h.withdraw(saying_id))


@router.post("/questions/{heard_id}/set-aside")
def set_aside(heard_id: UUID, change: Change = Depends()):
    return change.run("SET_ASIDE", {"id": str(heard_id)}, lambda h: h.set_aside(heard_id))
