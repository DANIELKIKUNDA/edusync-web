"""Questions about several schools at once: in the space of an organisation, and for the team of the platform. Read only.

POST /organisation/questions, GET /organisation/questions/examples, POST /organisation/questions/print
POST /platform/questions/ask, GET /platform/questions/ask/examples, POST /platform/questions/ask/print     right: platform.schools.read
"""
from __future__ import annotations

from collections.abc import Iterator
from dataclasses import asdict

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field

from edusync.adapters.documents.question_answer import answer_pdf
from edusync.adapters.network_reads import OrganisationReads, PlatformReads
from edusync.bootstrap.dependencies import get_services, require_platform_actor
from edusync.bootstrap.services import AppServices
from edusync.modules.organisations.api.session import require_organisation_actor
from edusync.modules.organisations.domain.members import OrganisationActor
from edusync.modules.questions.application.network import AskNetworkHandler
from edusync.shared.application.context import ActorContext

organisation_router = APIRouter(tags=["Espace de l’organisation — questions"])
platform_router = APIRouter(tags=["Plateforme EduSync — questions sur les écoles"])
READ = "platform.schools.read"


class Asked(BaseModel):
    question: str = Field(min_length=1, max_length=200)


def _organisation(actor: OrganisationActor = Depends(require_organisation_actor), services: AppServices = Depends(get_services)) -> Iterator[AskNetworkHandler]:
    with services.platform_db.platform_transaction() as conn:
        yield AskNetworkHandler(OrganisationReads(conn, services.tenant_db, actor))


def _platform(actor: ActorContext = Depends(require_platform_actor), services: AppServices = Depends(get_services)) -> Iterator[AskNetworkHandler]:
    actor.require(READ)
    with services.platform_db.platform_transaction() as conn:
        yield AskNetworkHandler(PlatformReads(conn, services.tenant_db))


def _answer(handler: AskNetworkHandler, text: str) -> dict:
    answer, proposed = handler.ask(text)
    return {**asdict(answer), "proposed": proposed, "goes_on": False}


def _paper(handler: AskNetworkHandler, text: str) -> Response:
    answer, _ = handler.ask(text)
    if not answer.understood:
        raise HTTPException(422, "Cette question n’a pas de réponse à imprimer.")
    pdf = answer_pdf(handler.reads.name, text, answer, handler.reads.today())
    return Response(pdf, media_type="application/pdf", headers={"Content-Disposition": 'inline; filename="Reponse-EduSync.pdf"', "Cache-Control": "no-store"})


@organisation_router.post("/questions")
def ask(body: Asked, handler: AskNetworkHandler = Depends(_organisation)):
    return _answer(handler, body.question)


@organisation_router.get("/questions/examples")
def examples(handler: AskNetworkHandler = Depends(_organisation)):
    return {"items": handler.examples()}


@organisation_router.post("/questions/print")
def on_paper(body: Asked, handler: AskNetworkHandler = Depends(_organisation)):
    return _paper(handler, body.question)


@platform_router.post("/questions/ask")
def ask_every_school(body: Asked, handler: AskNetworkHandler = Depends(_platform)):
    return _answer(handler, body.question)


@platform_router.get("/questions/ask/examples")
def platform_examples(handler: AskNetworkHandler = Depends(_platform)):
    return {"items": handler.examples()}


@platform_router.post("/questions/ask/print")
def platform_paper(body: Asked, handler: AskNetworkHandler = Depends(_platform)):
    return _paper(handler, body.question)
