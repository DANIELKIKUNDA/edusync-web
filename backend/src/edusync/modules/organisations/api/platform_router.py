"""Platform — the organisations (owner, 2026-12-26).

GET  /platform/organisations[?q&kind&status]                 platform.organisations.read
GET  /platform/organisations/free-schools[?q]                the schools that belong to no organisation
GET  /platform/organisations/{id}                            sheet: settings, schools, members, history
POST /platform/organisations                                 platform.organisations.manage + recent code, like all that follows
PUT  /platform/organisations/{id}  ·  PUT …/{id}/policy  ·  POST …/{id}/suspend  ·  POST …/{id}/reopen
POST …/{id}/schools  ·  POST …/{id}/schools/{school}/detach
POST …/{id}/members  ·  PUT …/{id}/members/{user}  ·  POST …/{id}/members/{user}/withdraw
Each change: Idempotency-Key and audit record.
"""
from __future__ import annotations

from collections.abc import Callable
from contextlib import contextmanager
from dataclasses import replace
from typing import Any
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, Header, HTTPException, Response
from pydantic import BaseModel, Field
from sqlalchemy.exc import IntegrityError

from edusync.adapters.organisation_read_model import PostgresOrganisationDirectory
from edusync.adapters.postgres_idempotency import PostgresIdempotencyRepository
from edusync.adapters.postgres_organisations import attachment_handler, member_handler, organisation_handler
from edusync.bootstrap.dependencies import get_services, require_platform_actor, require_recent_mfa
from edusync.bootstrap.services import AppServices
from edusync.modules.organisations.application.commands import Description, PolicyChoice
from edusync.modules.organisations.application.queries import RegisterQueries
from edusync.modules.organisations.domain.organisation import Contact
from edusync.shared.application.context import ActorContext
from edusync.shared.application.idempotency import IdempotentExecutor
from edusync.shared.domain.concurrency import IdempotencyConflict, IdempotencyInProgress

router = APIRouter(tags=["Plateforme EduSync — organisations"])
READ, MANAGE = "platform.organisations.read", "platform.organisations.manage"
_EMAIL = r"^[^@\s]+@[^@\s]+\.[^@\s]+$"


class DescriptionIn(BaseModel):
    name: str = Field(max_length=200)
    kind: str = Field(max_length=16)
    contact_name: str | None = Field(None, max_length=180)
    contact_phone: str | None = Field(None, max_length=40)
    contact_email: str | None = Field(None, max_length=320)

    def wanted(self) -> Description:
        return Description(self.name, self.kind, Contact.typed(self.model_dump()))


class DescriptionChange(DescriptionIn):
    version: int = Field(ge=1)


class PolicyIn(BaseModel):
    subjects: list[str] = Field(max_length=20)
    dropout_alert: int
    payment_alert: int
    version: int = Field(ge=1)


class ReasonIn(BaseModel):
    reason: str = Field(max_length=500)


class SchoolIn(BaseModel):
    school_id: UUID


class MemberIn(BaseModel):
    email: str = Field(min_length=3, max_length=320, pattern=_EMAIL)
    full_name: str = Field(min_length=2, max_length=180)
    role: str = Field(max_length=16)


class RoleIn(BaseModel):
    role: str = Field(max_length=16)


@contextmanager
def _reading(actor: ActorContext, services: AppServices):
    actor.require(READ)
    with services.platform_db.platform_transaction() as conn:
        yield RegisterQueries(PostgresOrganisationDirectory(conn))


class Change:
    """One change of the platform: the right, the recent code, the key, one transaction."""
    def __init__(self, response: Response, idempotency_key: str | None = Header(None, alias="Idempotency-Key"),
                 actor: ActorContext = Depends(require_platform_actor), services: AppServices = Depends(get_services)):
        self.response, self.services = response, services
        self.key = (idempotency_key or "").strip()
        if not 1 <= len(self.key) <= 180:
            raise HTTPException(400, "En-tête Idempotency-Key obligatoire pour cette modification")
        actor.require(MANAGE)
        require_recent_mfa(services, actor, MANAGE)
        self.actor = replace(actor, correlation_id=uuid4(), idempotency_key=self.key)

    def run(self, operation: str, payload: dict[str, Any], act: Callable[[Any], dict[str, Any] | None], status: int = 200) -> dict[str, Any]:
        try:
            with self.services.platform_db.platform_transaction() as conn:
                result = IdempotentExecutor(PostgresIdempotencyRepository(conn)).execute(
                    scope_key="platform", idempotency_key=self.key, operation=f"PLATFORM_ORGANISATION_{operation}", payload=payload, school_id=None,
                    actor_user_id=str(self.actor.user_id), action=lambda: (status, act(conn) or {"done": True}))
        except IdempotencyInProgress as exc:
            raise HTTPException(409, str(exc), headers={"Retry-After": "1"}) from exc
        except IdempotencyConflict as exc:
            raise HTTPException(409, str(exc)) from exc
        except IntegrityError as exc:
            raise HTTPException(409, "Une autre personne vient de faire la même chose : rechargez la page.") from exc
        self.response.status_code = result.status_code
        self.response.headers["Idempotent-Replayed"] = "true" if result.replayed else "false"
        return result.body


@router.get("/organisations")
def list_organisations(q: str | None = None, kind: str | None = None, status: str | None = None, actor: ActorContext = Depends(require_platform_actor),
                       services: AppServices = Depends(get_services)):
    with _reading(actor, services) as register:
        return {"items": register.search(q, kind, status), "can_manage": MANAGE in actor.permissions}


@router.get("/organisations/free-schools")
def free_schools(q: str | None = None, actor: ActorContext = Depends(require_platform_actor), services: AppServices = Depends(get_services)):
    with _reading(actor, services) as register:
        return {"items": register.free_schools(q)}


@router.get("/organisations/{organisation_id}")
def organisation_sheet(organisation_id: UUID, actor: ActorContext = Depends(require_platform_actor), services: AppServices = Depends(get_services)):
    with _reading(actor, services) as register:
        return {**register.sheet(organisation_id), "can_manage": MANAGE in actor.permissions}


@router.post("/organisations", status_code=201)
def create_organisation(body: DescriptionIn, change: Change = Depends()):
    wanted = body.wanted()
    return change.run("CREATE", body.model_dump(), lambda conn: {"id": str(organisation_handler(conn, change.actor).create(wanted))}, status=201)


@router.put("/organisations/{organisation_id}")
def describe_organisation(organisation_id: UUID, body: DescriptionChange, change: Change = Depends()):
    wanted = body.wanted()
    return change.run("DESCRIBE", {"id": str(organisation_id), **body.model_dump()},
                      lambda conn: organisation_handler(conn, change.actor).describe(organisation_id, wanted, version=body.version))


@router.put("/organisations/{organisation_id}/policy")
def set_policy(organisation_id: UUID, body: PolicyIn, change: Change = Depends()):
    choice = PolicyChoice(body.subjects, body.dropout_alert, body.payment_alert, body.version)
    return change.run("POLICY", {"id": str(organisation_id), **body.model_dump()},
                      lambda conn: organisation_handler(conn, change.actor).set_policy(organisation_id, choice))


@router.post("/organisations/{organisation_id}/suspend")
def suspend_organisation(organisation_id: UUID, body: ReasonIn, change: Change = Depends()):
    return change.run("SUSPEND", {"id": str(organisation_id), "reason": body.reason},
                      lambda conn: organisation_handler(conn, change.actor).suspend(organisation_id, body.reason))


@router.post("/organisations/{organisation_id}/reopen")
def reopen_organisation(organisation_id: UUID, body: ReasonIn, change: Change = Depends()):
    return change.run("REOPEN", {"id": str(organisation_id), "reason": body.reason},
                      lambda conn: organisation_handler(conn, change.actor).reopen(organisation_id, body.reason))


@router.post("/organisations/{organisation_id}/schools")
def attach_school(organisation_id: UUID, body: SchoolIn, change: Change = Depends()):
    return change.run("ATTACH", {"id": str(organisation_id), "school": str(body.school_id)},
                      lambda conn: attachment_handler(conn, change.actor).attach(organisation_id, body.school_id))


@router.post("/organisations/{organisation_id}/schools/{school_id}/detach")
def detach_school(organisation_id: UUID, school_id: UUID, body: ReasonIn, change: Change = Depends()):
    return change.run("DETACH", {"id": str(organisation_id), "school": str(school_id), "reason": body.reason},
                      lambda conn: attachment_handler(conn, change.actor).detach(organisation_id, school_id, body.reason))


@router.post("/organisations/{organisation_id}/members", status_code=201)
def add_member(organisation_id: UUID, body: MemberIn, change: Change = Depends()):
    shown_once: dict[str, str] = {}                    # lives in this request only: never stored, never audited, never replayed

    def act(conn):
        person = member_handler(conn, change.actor).add(organisation_id, email=body.email, full_name=body.full_name, role=body.role)
        if person.temporary_password:
            shown_once["temporary_password"] = person.temporary_password
        return {"user_id": str(person.id), "email": person.email, "full_name": person.full_name, "account": "CREATED" if person.temporary_password else "EXISTING"}
    body_out = change.run("MEMBER_ADD", {"id": str(organisation_id), **body.model_dump()}, act, status=201)
    change.response.headers["Cache-Control"] = "no-store"
    return {**body_out, "temporary_password": shown_once.get("temporary_password")}


@router.put("/organisations/{organisation_id}/members/{user_id}")
def change_member_role(organisation_id: UUID, user_id: UUID, body: RoleIn, change: Change = Depends()):
    return change.run("MEMBER_ROLE", {"id": str(organisation_id), "user": str(user_id), "role": body.role},
                      lambda conn: member_handler(conn, change.actor).change_role(organisation_id, user_id, body.role))


@router.post("/organisations/{organisation_id}/members/{user_id}/withdraw")
def withdraw_member(organisation_id: UUID, user_id: UUID, body: ReasonIn, change: Change = Depends()):
    return change.run("MEMBER_WITHDRAW", {"id": str(organisation_id), "user": str(user_id), "reason": body.reason},
                      lambda conn: member_handler(conn, change.actor).withdraw(organisation_id, user_id, body.reason))
