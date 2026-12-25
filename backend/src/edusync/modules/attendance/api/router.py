"""Présences — the roll call (owner, 2026-12-24).

GET  /pedagogy/attendance/day[?day]            the calls of a day in the classes of the person
GET  /pedagogy/attendance/class/{id}[?day]     the pupils of one class and its calls that day
POST /pedagogy/attendance/calls                make a call (Idempotency-Key: a call made without network is sent once)
POST /pedagogy/attendance/corrections          change one pupil of a call, with the reason
POST /pedagogy/attendance/excuses              justify the absences of a pupil (Idempotency-Key); …/excuses/{id}/withdraw
GET  /pedagogy/attendance/callers              who may replace a titular; POST …/covers, …/covers/{id}/withdraw
GET  /pedagogy/attendance/report?since&until   absent and late pupils, rates per class (31 days at most)
GET  /pedagogy/attendance/register/{id}?month  the register of a month, its average, the average of the year
GET  /pedagogy/attendance/register/{id}/pdf?month   the same on paper
GET  /pedagogy/attendance/watch                pupils to follow, with the message ready for the family
POST /pedagogy/attendance/contacts             the family was contacted (Idempotency-Key)
GET|PUT /pedagogy/attendance/settings          days of class, one or two calls; POST …/days-off, …/holidays, …/days-off/{id}/withdraw
"""
from __future__ import annotations

import json
from datetime import date
from typing import Any, Callable
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response
from pydantic import BaseModel, Field

from edusync.adapters.postgres_attendance import PostgresRegister
from edusync.adapters.postgres_attendance_watch import PostgresWatchDesk
from edusync.adapters.postgres_checkout_tender import PostgresAuditTrail
from edusync.adapters.postgres_idempotency import PostgresIdempotencyRepository
from edusync.bootstrap.dependencies import AppServices, get_services, require_school_actor
from edusync.modules.attendance.application.commands import AbsenceHandler, AlreadyCalled, CallHandler, CorrectCall, ExcusePupil, MakeCall, SchoolDaysHandler
from edusync.modules.attendance.application.queries import AttendanceQueries
from edusync.modules.attendance.application.register_pdf import register_pdf
from edusync.modules.attendance.application.rights import CONFIGURE, READ, TAKE, WRITE, Member
from edusync.modules.attendance.application.watch import ContactHandler, NoteContact, WatchQueries
from edusync.modules.documents.application.letterhead import load_school_identity
from edusync.modules.school_modules.api.guard import require_pedagogy, school_has_module
from edusync.modules.school_modules.domain.catalog import PARENTS
from edusync.shared.application.context import ActorContext
from edusync.shared.application.idempotency import IdempotencyConflict, IdempotencyInProgress, IdempotentExecutor
from edusync.shared.infrastructure.replay import is_replay, made_at
from edusync.shared.infrastructure.school_time import school_now, school_time

router = APIRouter(tags=["Présences"], dependencies=[Depends(require_pedagogy)])       # the school must have the module, on every route
MOMENT = "^(ENTRY|EXIT)$"


def _need(actor: ActorContext, *rights: str) -> None:
    if not actor.permissions & set(rights):
        raise HTTPException(403, f"Permission requise: {rights[0]}")


def _member(actor: ActorContext) -> Member:
    return Member(actor.permissions, actor.scopes_for(TAKE), actor.scopes_for(READ), actor.scopes_for(WRITE))


def _answer(services: AppServices, actor: ActorContext, work: Callable[[Any], Any]) -> Any:
    with services.tenant_db.tenant_transaction(school_id=actor.school_id, user_id=actor.user_id) as conn:
        try:
            return work(conn)
        except PermissionError as e:
            raise HTTPException(403, str(e)) from e
        except LookupError as e:
            raise HTTPException(404, str(e)) from e
        except (AlreadyCalled, IdempotencyConflict, IdempotencyInProgress) as e:
            raise HTTPException(409, str(e)) from e
        except ValueError as e:
            raise HTTPException(422, str(e)) from e


def _queries(conn, actor: ActorContext, services: AppServices) -> AttendanceQueries:
    return AttendanceQueries(PostgresRegister(conn, actor, services.platform_db), _member(actor), school_now().date())


@router.get("/day")
def day_calls(day: date | None = None, actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services)):
    _need(actor, TAKE, READ)
    return _answer(services, actor, lambda c: _queries(c, actor, services).day(day or school_now().date()))


@router.get("/class/{class_id}")
def class_call(class_id: UUID, day: date | None = None, actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services)):
    _need(actor, TAKE, READ)
    return _answer(services, actor, lambda c: _queries(c, actor, services).room(class_id, day or school_now().date()))


@router.get("/report")
def report(since: date, until: date, actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services)):
    _need(actor, TAKE, READ)
    if not 0 <= (until - since).days <= 31:
        raise HTTPException(422, "Choisissez un jour, une semaine ou un mois.")
    return _answer(services, actor, lambda c: _queries(c, actor, services).report(since, until))


@router.get("/register/{class_id}")
def register(class_id: UUID, month: str = Query(pattern=r"^20\d\d-(0[1-9]|1[0-2])$"), actor: ActorContext = Depends(require_school_actor),
             services: AppServices = Depends(get_services)):
    _need(actor, TAKE, READ)
    return _answer(services, actor, lambda c: _queries(c, actor, services).month(class_id, int(month[:4]), int(month[5:])))


@router.get("/register/{class_id}/pdf")
def register_on_paper(class_id: UUID, month: str = Query(pattern=r"^20\d\d-(0[1-9]|1[0-2])$"), actor: ActorContext = Depends(require_school_actor),
                      services: AppServices = Depends(get_services)):
    _need(actor, TAKE, READ)
    school, data = _answer(services, actor, lambda c: (load_school_identity(c, actor.school_id), _queries(c, actor, services).month(class_id, int(month[:4]), int(month[5:]))))
    name = "".join(ch if ch.isascii() and ch.isalnum() else "-" for ch in data["class"]["label"])
    return Response(register_pdf(school, data), media_type="application/pdf", headers={"Content-Disposition": f'inline; filename="Registre-{name}-{month}.pdf"'})


# ------------------------------------------------------------------------------------------------ pupils to follow
@router.get("/watch")
def watch(actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services)):
    _need(actor, TAKE, READ)
    portal = WRITE in actor.permissions and school_has_module(services, actor.school_id, PARENTS)
    return _answer(services, actor, lambda c: WatchQueries(PostgresRegister(c, actor, services.platform_db), PostgresWatchDesk(c, actor, services.platform_db),
                                                           _member(actor), school_now().date(), portal).pupils())


class ContactBody(BaseModel):
    class_id: UUID
    student_id: UUID
    how: str = Field(pattern="^(CALL|MESSAGE|MEETING|UNREACHABLE)$")
    note: str = Field(default="", max_length=200)


@router.post("/contacts", status_code=201)
def note_contact(body: ContactBody, idempotency_key: str | None = Header(None, alias="Idempotency-Key"), actor: ActorContext = Depends(require_school_actor),
                 services: AppServices = Depends(get_services)):
    _need(actor, WRITE)

    def handler(conn):
        return ContactHandler(PostgresRegister(conn, actor, services.platform_db), PostgresWatchDesk(conn, actor, services.platform_db), PostgresAuditTrail(conn, actor),
                              _member(actor), school_now().date())
    return _exactly_once(services, actor, idempotency_key, "ATTENDANCE_CONTACT", body, handler, lambda h: h.note(NoteContact(body.class_id, body.student_id, body.how, body.note)))


# ------------------------------------------------------------------------------------------------ make and correct a call
class CallBody(BaseModel):
    class_id: UUID
    day: date
    moment: str = Field(default="ENTRY", pattern=MOMENT)
    pupils: list[UUID] = Field(min_length=1, max_length=400)          # everybody shown on the list
    absent: list[UUID] = Field(default_factory=list, max_length=400)
    late: list[UUID] = Field(default_factory=list, max_length=400)


class CorrectionBody(BaseModel):
    class_id: UUID
    day: date
    moment: str = Field(default="ENTRY", pattern=MOMENT)
    student_id: UUID
    status: str = Field(pattern="^(PRESENT|ABSENT|LATE)$")
    reason: str = Field(min_length=3, max_length=200)


def _once(services: AppServices, actor: ActorContext, key: str | None, operation: str, body: BaseModel, work: Callable[[Any], dict], handler: type = CallHandler) -> dict:
    _need(actor, TAKE)
    return _exactly_once(services, actor, key, operation, body,
                         lambda conn: handler(PostgresRegister(conn, actor, services.platform_db), PostgresAuditTrail(conn, actor), _member(actor), school_now().date()), work)


def _exactly_once(services: AppServices, actor: ActorContext, key: str | None, operation: str, body: BaseModel, handler: Callable[[Any], Any], work: Callable[[Any], dict]) -> dict:
    key = (key or "").strip()
    if len(key) > 180:
        raise HTTPException(400, "Idempotency-Key trop longue")

    def run(conn):
        h = handler(conn)
        if not key:
            return work(h)
        return IdempotentExecutor(PostgresIdempotencyRepository(conn)).execute(
            scope_key=str(actor.school_id), idempotency_key=key, operation=operation, payload=json.loads(body.model_dump_json()),
            school_id=str(actor.school_id), actor_user_id=str(actor.user_id), action=lambda: (201, work(h))).body
    return _answer(services, actor, run)


@router.post("/calls", status_code=201)
def make_call(body: CallBody, idempotency_key: str | None = Header(None, alias="Idempotency-Key"), actor: ActorContext = Depends(require_school_actor),
              services: AppServices = Depends(get_services)):
    now, noted = school_now(), school_time(made_at()) if is_replay() else None
    call = MakeCall(body.class_id, body.day, body.moment, *([str(x) for x in ids] for ids in (body.pupils, body.absent, body.late)),
                    taken_at=min(noted, now) if noted else now)
    return _once(services, actor, idempotency_key, "ATTENDANCE_CALL", body, lambda h: h.make(call))


@router.post("/corrections", status_code=201)
def correct_call(body: CorrectionBody, idempotency_key: str | None = Header(None, alias="Idempotency-Key"), actor: ActorContext = Depends(require_school_actor),
                 services: AppServices = Depends(get_services)):
    return _once(services, actor, idempotency_key, "ATTENDANCE_CORRECTION", body,
                 lambda h: h.correct(CorrectCall(body.class_id, body.day, body.moment, body.student_id, body.status, body.reason)))


# ------------------------------------------------------------------------------------------------ justify an absence, replace the titular
class ExcuseBody(BaseModel):
    class_id: UUID
    student_id: UUID
    starts_on: date
    ends_on: date
    reason: str = Field(max_length=12)
    note: str = Field(default="", max_length=200)


class WithdrawExcuseBody(BaseModel):
    class_id: UUID
    student_id: UUID


class CoverBody(BaseModel):
    class_id: UUID
    membership_id: UUID
    starts_on: date
    ends_on: date


class WithdrawCoverBody(BaseModel):
    class_id: UUID


@router.post("/excuses", status_code=201)
def justify(body: ExcuseBody, idempotency_key: str | None = Header(None, alias="Idempotency-Key"), actor: ActorContext = Depends(require_school_actor),
            services: AppServices = Depends(get_services)):
    return _once(services, actor, idempotency_key, "ATTENDANCE_EXCUSE", body,
                 lambda h: h.excuse(ExcusePupil(body.class_id, body.student_id, body.starts_on, body.ends_on, body.reason, body.note)), AbsenceHandler)


def _absence(services: AppServices, actor: ActorContext, work: Callable[[AbsenceHandler], None]) -> dict:
    def run(conn):
        work(AbsenceHandler(PostgresRegister(conn, actor, services.platform_db), PostgresAuditTrail(conn, actor), _member(actor), school_now().date()))
        return {"done": True}
    return _answer(services, actor, run)


@router.post("/excuses/{excuse_id}/withdraw")
def withdraw_excuse(excuse_id: UUID, body: WithdrawExcuseBody, actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services)):
    _need(actor, TAKE)
    return _absence(services, actor, lambda h: h.withdraw_excuse(body.class_id, body.student_id, excuse_id))


@router.get("/callers")
def callers(actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services)):
    _need(actor, READ)
    return {"people": _answer(services, actor, lambda c: _queries(c, actor, services).callers())}


@router.post("/covers", status_code=201)
def entrust(body: CoverBody, actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services)):
    _need(actor, READ)
    return _absence(services, actor, lambda h: h.entrust(body.class_id, body.membership_id, body.starts_on, body.ends_on))


@router.post("/covers/{cover_id}/withdraw")
def take_back(cover_id: UUID, body: WithdrawCoverBody, actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services)):
    _need(actor, READ)
    return _absence(services, actor, lambda h: h.take_back(body.class_id, cover_id))


# ------------------------------------------------------------------------------------------------ the days of the school
class DaysBody(BaseModel):
    saturday: bool
    twice: list[str] = Field(default_factory=list, max_length=2)


class DayOffBody(BaseModel):
    label: str = Field(max_length=80)
    starts_on: date
    ends_on: date


@router.get("/settings")
def settings(actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services)):
    _need(actor, TAKE, READ, CONFIGURE)
    return _answer(services, actor, lambda c: _queries(c, actor, services).settings())


def _set_days(services: AppServices, actor: ActorContext, work: Callable[[SchoolDaysHandler], Any]) -> dict:
    _need(actor, CONFIGURE)

    def run(conn):
        work(SchoolDaysHandler(PostgresRegister(conn, actor, services.platform_db), PostgresAuditTrail(conn, actor)))
        return _queries(conn, actor, services).settings()
    return _answer(services, actor, run)


@router.put("/settings")
def choose_days(body: DaysBody, actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services)):
    return _set_days(services, actor, lambda h: h.choose(body.saturday, body.twice))


@router.post("/settings/days-off", status_code=201)
def add_day_off(body: DayOffBody, actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services)):
    return _set_days(services, actor, lambda h: h.close(body.label, body.starts_on, body.ends_on))


@router.post("/settings/holidays", status_code=201)
def add_holidays(actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services)):
    return _set_days(services, actor, lambda h: h.close_legal_holidays())


@router.post("/settings/days-off/{day_off_id}/withdraw")
def withdraw_day_off(day_off_id: UUID, actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services)):
    return _set_days(services, actor, lambda h: h.reopen(day_off_id))
