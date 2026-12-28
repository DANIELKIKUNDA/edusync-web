"""Portail parents, the school's side (owner, 2026-12-25).

GET  /parents/classes                          the classes, and how many parents entered
GET  /parents/classes/{id}                     its pupils: parent, phone, access
POST /parents/classes/{id}/codes               new codes → the papers to print (the codes are shown this once, never kept)
POST /parents/classes/{id}/guardians/{g}/withdraw   the parent no longer enters
GET|PUT /parents/settings                      what the parents see
GET|PUT /parents/reminders                     the fees reminders EduSync sends by itself, and when (GET with choices = a preview)
POST /parents/classes/{id}/messages            write to the parents of a class, or invite them
POST /parents/announcements                    one « communiqué » for the whole school or some classes
POST /parents/announcements/audience           a read: how many parents it would reach (POST for the long list of classes)
GET  /parents/messages                         what was sent, and how many read it
"""
from __future__ import annotations

import base64
from dataclasses import asdict, replace
from datetime import date, datetime, time, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field

from edusync.adapters.documents.parent_codes import papers_pdf
from edusync.adapters.postgres_checkout_tender import PostgresAuditTrail
from edusync.adapters.postgres_parent_notices import PostgresSchoolMail
from edusync.adapters.postgres_parent_register import PostgresParentRegister
from edusync.adapters.postgres_parent_reminders import PostgresReminderChoices
from edusync.bootstrap.dependencies import get_services
from edusync.bootstrap.services import AppServices
from edusync.adapters.postgres_school_identity import load_school_identity
from edusync.modules.parents.api.session import ParentSecrets
from edusync.modules.parents.application.mail import SEND, Announce, MailHandler, MailQueries, Write
from edusync.modules.parents.application.reminders import choose, plan
from edusync.modules.parents.application.school import CONFIGURE, MANAGE, AccessHandler, AccessQueries, HandOver
from edusync.modules.parents.domain.opening import Opening
from edusync.modules.parents.domain.reminders import Rhythm
from edusync.modules.school_modules.api.guard import require_parents
from edusync.shared.application.context import ActorContext
from edusync.shared.infrastructure.school_time import school_now

router = APIRouter(tags=["Portail parents — école"])


class CodesInput(BaseModel):
    student_ids: list[UUID] = Field(min_length=1, max_length=200)


class MessageInput(BaseModel):
    student_ids: list[UUID] = Field(min_length=1, max_length=200)
    text: str = Field(max_length=700)
    sending: UUID
    meet_on: date | None = None
    meet_at: time | None = None


class AudienceInput(BaseModel):
    class_ids: list[UUID] = Field(min_length=1, max_length=300)


class AnnouncementInput(AudienceInput):
    text: str = Field(max_length=700)
    sending: UUID


class SettingsInput(BaseModel):
    payments: bool
    bulletins: bool
    attendance: bool
    conduct: bool
    homework: bool = True
    bulletin_rule: str = Field(max_length=12)


class RemindersInput(BaseModel):
    on: bool
    reminder_day: int
    stop_day: int
    turns_away: bool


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


def _reads(actor: ActorContext):
    return tuple(scope for right in (MANAGE, SEND) if right in actor.permissions for scope in actor.scopes_for(right))


def _mail(actor, conn, register) -> MailHandler:
    return MailHandler(register, PostgresSchoolMail(conn, actor.school_id, actor.user_id), actor.scopes_for(SEND), PostgresAuditTrail(conn, actor), school_now().date())


def _sent_mail(actor, conn, register) -> MailQueries:
    return MailQueries(register, PostgresSchoolMail(conn, actor.school_id, actor.user_id), actor.scopes_for(SEND))


def _handler(services, actor, conn, register) -> AccessHandler:
    return AccessHandler(register, actor.scopes_for(MANAGE), PostgresAuditTrail(conn, actor), ParentSecrets(services).fingerprint, datetime.now(timezone.utc))


@router.get("/classes")
def classes(actor: ActorContext = Depends(require_parents), services: AppServices = Depends(get_services)):
    _need(actor, MANAGE, SEND)
    return {"items": _work(services, actor, lambda conn, r: AccessQueries(r, _reads(actor)).classes()), "can_configure": CONFIGURE in actor.permissions,
            "can_give_codes": MANAGE in actor.permissions, "can_write": SEND in actor.permissions}


@router.get("/classes/{class_id}")
def pupils(class_id: UUID, actor: ActorContext = Depends(require_parents), services: AppServices = Depends(get_services)):
    _need(actor, MANAGE, SEND)
    return {"items": _work(services, actor, lambda conn, r: AccessQueries(r, _reads(actor)).pupils(str(class_id)))}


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


@router.post("/classes/{class_id}/messages")
def write(class_id: UUID, body: MessageInput, actor: ActorContext = Depends(require_parents), services: AppServices = Depends(get_services)):
    _need(actor, SEND)
    command = Write(str(class_id), tuple(str(s) for s in body.student_ids), body.text, str(body.sending), body.meet_on, body.meet_at)
    return _work(services, actor, lambda conn, r: _mail(actor, conn, r).write(command))


@router.post("/announcements/audience")
def audience(body: AudienceInput, actor: ActorContext = Depends(require_parents), services: AppServices = Depends(get_services)):
    _need(actor, SEND)
    return _work(services, actor, lambda conn, r: _sent_mail(actor, conn, r).audience(tuple(str(c) for c in body.class_ids)))


@router.post("/announcements")
def announce(body: AnnouncementInput, actor: ActorContext = Depends(require_parents), services: AppServices = Depends(get_services)):
    _need(actor, SEND)
    command = Announce(tuple(str(c) for c in body.class_ids), body.text, str(body.sending))
    return _work(services, actor, lambda conn, r: _mail(actor, conn, r).announce(command))


@router.get("/messages")
def sent(actor: ActorContext = Depends(require_parents), services: AppServices = Depends(get_services)):
    _need(actor, SEND)
    return {"items": _work(services, actor, lambda conn, r: _sent_mail(actor, conn, r).sent())}


@router.get("/settings")
def settings(actor: ActorContext = Depends(require_parents), services: AppServices = Depends(get_services)):
    _need(actor, CONFIGURE, MANAGE)
    return {**asdict(_work(services, actor, lambda conn, r: r.opening())), "can_configure": CONFIGURE in actor.permissions}


@router.put("/settings", status_code=204)
def save_settings(body: SettingsInput, actor: ActorContext = Depends(require_parents), services: AppServices = Depends(get_services)):
    _need(actor, CONFIGURE)
    _work(services, actor, lambda conn, r: _handler(services, actor, conn, r).open(str(actor.school_id), Opening(**body.model_dump())))


@router.get("/reminders")
def reminders(on: bool | None = None, reminder_day: int | None = None, stop_day: int | None = None, turns_away: bool | None = None,
              actor: ActorContext = Depends(require_parents), services: AppServices = Depends(get_services)):
    _need(actor, CONFIGURE, MANAGE)
    tried = {k: v for k, v in (("on", on), ("reminder_day", reminder_day), ("stop_day", stop_day), ("turns_away", turns_away)) if v is not None}

    def read(conn, _):
        choices = PostgresReminderChoices(conn, actor.school_id, actor.user_id)
        return plan(replace(choices.rhythm(), **tried), choices, school_now().date())
    return {**_work(services, actor, read), "can_configure": CONFIGURE in actor.permissions}


@router.put("/reminders")
def save_reminders(body: RemindersInput, actor: ActorContext = Depends(require_parents), services: AppServices = Depends(get_services)):
    _need(actor, CONFIGURE)
    out = _work(services, actor, lambda conn, r: choose(Rhythm(**body.model_dump()), PostgresReminderChoices(conn, actor.school_id, actor.user_id),
                                                        PostgresAuditTrail(conn, actor), str(actor.school_id), school_now().date()))
    return {**out, "can_configure": True}
