"""POST and not GET: a question may hold a pupil's name, which has no place in an address or a server log. The answer writes nothing;
a question with no answer is noted for the team that trains the engine, without any name, school or person."""
from __future__ import annotations

import logging
from dataclasses import asdict
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field
from sqlalchemy.exc import SQLAlchemyError

from edusync.adapters.documents.question_answer import answer_pdf
from edusync.adapters.postgres_question_training import PostgresNotebook, PostgresSchoolNames
from edusync.adapters.question_reads import SchoolQuestionReads
from edusync.bootstrap.dependencies import get_services, require_school_actor
from edusync.bootstrap.services import AppServices
from edusync.modules.questions.application.listening import HearHandler, NoteHandler
from edusync.modules.questions.application.queries import AskHandler
from edusync.modules.questions.domain.follow_up import KEPT
from edusync.modules.questions.domain.rights import examples
from edusync.modules.questions.domain.training import Heard
from edusync.modules.school_modules.api.guard import school_has_module
from edusync.modules.school_modules.domain.catalog import PARENTS, PEDAGOGY
from edusync.shared.application.context import ActorContext

router = APIRouter(tags=["Questions"])
log = logging.getLogger(__name__)


class NotRight(BaseModel):
    question: str = Field(min_length=1, max_length=200)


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


def _note(services: AppServices, heard: Heard | None) -> None:
    """The person has the answer already: a note that cannot be written never takes it away."""
    if heard is None:
        return
    try:
        with services.platform_db.platform_transaction() as conn:
            NoteHandler(PostgresNotebook(conn)).note(heard)
    except SQLAlchemyError as exc:
        log.warning("question not noted: %s", type(exc).__name__)


@router.post("")
def ask(body: Asked, actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services)):
    rights = _rights(actor, services)
    with services.tenant_db.tenant_transaction(school_id=actor.school_id, user_id=actor.user_id) as conn:
        handler = AskHandler(SchoolQuestionReads(conn, actor, services.platform_db), rights)
        answer, proposed, goes_on = handler.ask(body.question, body.before)
        heard = HearHandler(PostgresSchoolNames(conn, actor.school_id)).unclear(body.question, handler.unclear) if handler.unclear else None
    _note(services, heard)
    return {**asdict(answer), "proposed": proposed, "goes_on": goes_on}


@router.post("/print")
def on_paper(body: Asked, actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services)):
    """The whole list, to print or keep: the same answer, under the same rights."""
    with services.tenant_db.tenant_transaction(school_id=actor.school_id, user_id=actor.user_id) as conn:
        reads = SchoolQuestionReads(conn, actor, services.platform_db)
        answer, _, _ = AskHandler(reads, _rights(actor, services)).ask(body.question, body.before, every=True)
        if not answer.understood or answer.lesson:
            raise HTTPException(422, "Cette question n’a pas de réponse à imprimer.")
        pdf = answer_pdf(reads.school_name(), body.question, answer, reads.today())
    return Response(pdf, media_type="application/pdf", headers={"Content-Disposition": 'inline; filename="Reponse-EduSync.pdf"', "Cache-Control": "no-store"})


@router.post("/not-right")
def not_right(body: NotRight, actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services)):
    """« Ce n’est pas la bonne réponse »."""
    with services.tenant_db.tenant_transaction(school_id=actor.school_id, user_id=actor.user_id) as conn:
        heard = HearHandler(PostgresSchoolNames(conn, actor.school_id)).wrong(body.question)
    _note(services, heard)
    return {"done": True}


@router.get("/examples")
def proposed_questions(actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services)):
    return {"items": examples(_rights(actor, services))}


@router.get("/roster")
def roster(actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services)):
    """The pupils of the headcounts one by one (class, sex, birthday): kept by the device to answer about ages without network."""
    with services.tenant_db.tenant_transaction(school_id=actor.school_id, user_id=actor.user_id) as conn:
        return {"items": AskHandler(SchoolQuestionReads(conn, actor, services.platform_db), _rights(actor, services)).roster()}


@router.get("/lessons")
def my_lessons(actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services)):
    """The lessons of the person; the device keeps them, with the words that recognise them, to explain without network."""
    with services.tenant_db.tenant_transaction(school_id=actor.school_id, user_id=actor.user_id) as conn:
        return AskHandler(SchoolQuestionReads(conn, actor, services.platform_db), _rights(actor, services)).pocket()
