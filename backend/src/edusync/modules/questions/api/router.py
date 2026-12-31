"""POST and not GET: a question may hold a pupil's name, which has no place in an address or a server log. It writes nothing."""
from __future__ import annotations

from dataclasses import asdict
from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from edusync.adapters.question_reads import SchoolQuestionReads
from edusync.bootstrap.dependencies import get_services, require_school_actor
from edusync.bootstrap.services import AppServices
from edusync.modules.questions.application.queries import AskHandler
from edusync.modules.questions.domain.follow_up import KEPT
from edusync.modules.questions.domain.guides import held
from edusync.modules.questions.domain.rights import examples
from edusync.modules.school_modules.api.guard import school_has_module
from edusync.modules.school_modules.domain.catalog import PARENTS, PEDAGOGY
from edusync.shared.application.context import ActorContext

router = APIRouter(tags=["Questions"])


class Asked(BaseModel):
    question: str = Field(min_length=1, max_length=200)
    before: list[Annotated[str, Field(min_length=1, max_length=200)]] = Field(default_factory=list, max_length=KEPT)      # what « et en 7e ? » goes on from


def _rights(actor: ActorContext, services: AppServices) -> frozenset[str]:
    """Pedagogy and the parents' portal are modules the school may not have (the finance rights are already taken out of the actor)."""
    held = actor.permissions
    for begins, module in (("pedagogy.", PEDAGOGY), ("parents.", PARENTS)):
        if any(p.startswith(begins) for p in held) and not school_has_module(services, actor.school_id, module):
            held = frozenset(p for p in held if not p.startswith(begins))
    return held


@router.post("")
def ask(body: Asked, actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services)):
    rights = _rights(actor, services)
    with services.tenant_db.tenant_transaction(school_id=actor.school_id, user_id=actor.user_id) as conn:
        answer, proposed, goes_on = AskHandler(SchoolQuestionReads(conn, actor, services.platform_db), rights).ask(body.question, body.before)
    return {**asdict(answer), "proposed": proposed, "goes_on": goes_on}


@router.get("/examples")
def proposed_questions(actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services)):
    return {"items": examples(_rights(actor, services))}


@router.get("/lessons")
def my_lessons(actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services)):
    return {"items": [{"title": g.title, "steps": g.steps, "why": g.why, "first": g.first, "screen": asdict(g.screen)} for g in held(_rights(actor, services))]}
