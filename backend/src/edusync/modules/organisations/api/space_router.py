"""The space of an organisation, read only.

GET /organisation/me             who I am here and what the policy lets me see
GET /organisation/schools[?q]    the schools of my organisation (never a figure here), with what may be seen in each
GET /organisation/schools/{id}   one of them; the identifier of another school answers 404
GET /organisation/figures[.pdf]               the dashboard: every school added up by section, level, option and school
GET /organisation/schools/{id}/figures[.pdf]  the same for one school, down to its classes
GET /organisation/money[.pdf], /organisation/schools/{id}/money[.pdf]   the money, for a private promoter only
GET /organisation/results[.pdf], /organisation/schools/{id}/results[.pdf]   ?section&column: the results of one section, from the proclaimed lists
GET /organisation/attendance[.pdf], /organisation/schools/{id}/attendance[.pdf]   ?month=YYYY-MM: the calls of one month
GET /organisation/evolution[.pdf], /organisation/schools/{id}/evolution[.pdf]   this year beside last year; …/evolution/results?section&column for the rates
GET /organisation/work[.pdf]   what each school still has to finish, and its pupils in danger (counted, never named)
GET /organisation/report.pdf   the month on one page, for a meeting
GET /organisation/alerts, POST /organisation/alerts/seen    what differs between the schools, and « I have read it »
GET|PUT|DELETE /organisation/push              the notifications of this phone
GET /organisation/schools/{id}/pupils?q=, /classes/{class}/pupils, /pupils/{pupil}   inside a school, by name, when the policy opens it
"""
from __future__ import annotations

from collections.abc import Iterator
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, Field

from edusync.adapters.documents.organisation_attendance import attendance_pdf
from edusync.adapters.documents.organisation_evolution import evolution_pdf
from edusync.adapters.documents.organisation_figures import figures_pdf
from edusync.adapters.documents.organisation_money import money_pdf
from edusync.adapters.documents.organisation_report import report_pdf
from edusync.adapters.documents.organisation_results import results_pdf
from edusync.adapters.documents.organisation_work import work_pdf
from edusync.adapters.organisation_evolution_read_model import PostgresSchoolYears
from edusync.adapters.organisation_figures_read_model import PostgresSchoolCounts
from edusync.adapters.organisation_money_read_model import PostgresSchoolAccounts
from edusync.adapters.organisation_palmares_read_model import PostgresSchoolPalmares
from edusync.adapters.organisation_pupils_read_model import PostgresSchoolDoors
from edusync.adapters.organisation_read_model import PostgresPortfolio
from edusync.adapters.organisation_roll_calls_read_model import PostgresSchoolRollCalls
from edusync.adapters.organisation_work_read_model import PostgresSchoolWorks
from edusync.adapters.postgres_organisation_watch import PostgresSignalDesk
from edusync.bootstrap.dependencies import get_services
from edusync.bootstrap.services import AppServices
from edusync.modules.organisations.api.session import current_session, require_organisation_actor
from edusync.modules.organisations.application.attendance import AttendanceFigures
from edusync.modules.organisations.application.evolution import EvolutionQueries
from edusync.modules.organisations.application.figures import FigureQueries
from edusync.modules.organisations.application.money import MoneyQueries
from edusync.modules.organisations.application.pupils import PupilQueries
from edusync.modules.organisations.application.queries import SpaceQueries
from edusync.modules.organisations.application.report import ReportQueries
from edusync.modules.organisations.application.schooling import ResultQueries
from edusync.modules.organisations.application.signals import SeenHandler, SignalQueries
from edusync.modules.organisations.application.work import WorkQueries
from edusync.modules.organisations.domain.members import OrganisationActor
from edusync.shared.application.phones import DeviceHandler
from edusync.shared.infrastructure.school_time import school_now
from edusync.shared.messaging.public_config import public_push_config
from edusync.shared.messaging.sealing import PUSH_TOKEN, cipher, token_hash

router = APIRouter(tags=["Espace de l’organisation"])


def _space(actor: OrganisationActor = Depends(require_organisation_actor), services: AppServices = Depends(get_services)) -> Iterator[SpaceQueries]:
    with services.platform_db.platform_transaction() as conn:
        yield SpaceQueries(PostgresPortfolio(conn), actor)


def _figures(actor: OrganisationActor = Depends(require_organisation_actor), services: AppServices = Depends(get_services)) -> Iterator[FigureQueries]:
    with services.platform_db.platform_transaction() as conn:
        yield FigureQueries(PostgresPortfolio(conn), PostgresSchoolCounts(services.tenant_db), actor)


def _money(actor: OrganisationActor = Depends(require_organisation_actor), services: AppServices = Depends(get_services)) -> Iterator[MoneyQueries]:
    with services.platform_db.platform_transaction() as conn:
        yield MoneyQueries(PostgresPortfolio(conn), PostgresSchoolAccounts(services.tenant_db), actor)


def _results(actor: OrganisationActor = Depends(require_organisation_actor), services: AppServices = Depends(get_services)) -> Iterator[ResultQueries]:
    with services.platform_db.platform_transaction() as conn:
        yield ResultQueries(PostgresPortfolio(conn), PostgresSchoolPalmares(services.tenant_db), actor, school_now().date())


def _attendance(actor: OrganisationActor = Depends(require_organisation_actor), services: AppServices = Depends(get_services)) -> Iterator[AttendanceFigures]:
    with services.platform_db.platform_transaction() as conn:
        yield AttendanceFigures(PostgresPortfolio(conn), PostgresSchoolRollCalls(services.tenant_db), actor, school_now().date())


def _evolution(actor: OrganisationActor = Depends(require_organisation_actor), services: AppServices = Depends(get_services)) -> Iterator[EvolutionQueries]:
    with services.platform_db.platform_transaction() as conn:
        yield EvolutionQueries(PostgresPortfolio(conn), PostgresSchoolYears(services.tenant_db), actor, school_now().date())


def _work(actor: OrganisationActor = Depends(require_organisation_actor), services: AppServices = Depends(get_services)) -> Iterator[WorkQueries]:
    with services.platform_db.platform_transaction() as conn:
        yield WorkQueries(PostgresPortfolio(conn), PostgresSchoolWorks(services.tenant_db), actor, school_now().date())


def _report(actor: OrganisationActor = Depends(require_organisation_actor), services: AppServices = Depends(get_services)) -> Iterator[ReportQueries]:
    today = school_now().date()
    with services.platform_db.platform_transaction() as conn:
        schools = PostgresPortfolio(conn)
        yield ReportQueries(FigureQueries(schools, PostgresSchoolCounts(services.tenant_db), actor), AttendanceFigures(schools, PostgresSchoolRollCalls(services.tenant_db), actor, today),
                            MoneyQueries(schools, PostgresSchoolAccounts(services.tenant_db), actor), WorkQueries(schools, PostgresSchoolWorks(services.tenant_db), actor, today),
                            SignalQueries(PostgresSignalDesk(conn), actor), actor, today)


def _pupils(actor: OrganisationActor = Depends(require_organisation_actor), services: AppServices = Depends(get_services)) -> Iterator[PupilQueries]:
    today = school_now().date()
    with services.platform_db.platform_transaction() as conn:
        yield PupilQueries(PostgresPortfolio(conn), PostgresSchoolDoors(services.tenant_db, today), actor, today)


def _paper(pdf: bytes, name: str = "Effectifs") -> Response:
    return Response(pdf, media_type="application/pdf", headers={"Content-Disposition": f'inline; filename="{name}.pdf"', "Cache-Control": "no-store"})


@router.get("/me")
def me(space: SpaceQueries = Depends(_space)):
    return space.me()


@router.get("/schools")
def my_schools(q: str | None = None, space: SpaceQueries = Depends(_space)):
    return {"items": space.schools(q)}


@router.get("/schools/{school_id}")
def my_school(school_id: UUID, space: SpaceQueries = Depends(_space)):
    return space.school(school_id)


@router.get("/figures")
def figures(read: FigureQueries = Depends(_figures)):
    return read.whole()


@router.get("/figures.pdf")
def figures_on_paper(read: FigureQueries = Depends(_figures)):
    return _paper(figures_pdf(read.whole()))


@router.get("/schools/{school_id}/figures")
def school_figures(school_id: UUID, read: FigureQueries = Depends(_figures)):
    return read.school(school_id)


@router.get("/schools/{school_id}/figures.pdf")
def school_figures_on_paper(school_id: UUID, read: FigureQueries = Depends(_figures)):
    return _paper(figures_pdf(read.school(school_id)))


@router.get("/money")
def money(read: MoneyQueries = Depends(_money)):
    return read.whole()


@router.get("/money.pdf")
def money_on_paper(read: MoneyQueries = Depends(_money)):
    return _paper(money_pdf(read.whole()), "Argent")


@router.get("/schools/{school_id}/money")
def school_money(school_id: UUID, read: MoneyQueries = Depends(_money)):
    return read.school(school_id)


@router.get("/schools/{school_id}/money.pdf")
def school_money_on_paper(school_id: UUID, read: MoneyQueries = Depends(_money)):
    return _paper(money_pdf(read.school(school_id)), "Argent")


SECTION, COLUMN = Query(default=None, max_length=32), Query(default=None, max_length=8)


@router.get("/results")
def results(section: str | None = SECTION, column: str | None = COLUMN, read: ResultQueries = Depends(_results)):
    return read.whole(section, column)


@router.get("/results.pdf")
def results_on_paper(section: str | None = SECTION, column: str | None = COLUMN, read: ResultQueries = Depends(_results)):
    return _paper(results_pdf(read.whole(section, column)), "Resultats")


@router.get("/schools/{school_id}/results")
def school_results(school_id: UUID, section: str | None = SECTION, column: str | None = COLUMN, read: ResultQueries = Depends(_results)):
    return read.school(school_id, section, column)


@router.get("/schools/{school_id}/results.pdf")
def school_results_on_paper(school_id: UUID, section: str | None = SECTION, column: str | None = COLUMN, read: ResultQueries = Depends(_results)):
    return _paper(results_pdf(read.school(school_id, section, column)), "Resultats")


MONTH = Query(default=None, pattern=r"^20\d\d-(0[1-9]|1[0-2])$")


@router.get("/attendance")
def attendance(month: str | None = MONTH, read: AttendanceFigures = Depends(_attendance)):
    return read.whole(month)


@router.get("/attendance.pdf")
def attendance_on_paper(month: str | None = MONTH, read: AttendanceFigures = Depends(_attendance)):
    return _paper(attendance_pdf(read.whole(month)), "Presences")


@router.get("/schools/{school_id}/attendance")
def school_attendance(school_id: UUID, month: str | None = MONTH, read: AttendanceFigures = Depends(_attendance)):
    return read.school(school_id, month)


@router.get("/schools/{school_id}/attendance.pdf")
def school_attendance_on_paper(school_id: UUID, month: str | None = MONTH, read: AttendanceFigures = Depends(_attendance)):
    return _paper(attendance_pdf(read.school(school_id, month)), "Presences")


@router.get("/work")
def work(read: WorkQueries = Depends(_work)):
    return read.whole()


@router.get("/work.pdf")
def work_on_paper(read: WorkQueries = Depends(_work)):
    return _paper(work_pdf(read.whole()), "Suivi")


@router.get("/report.pdf")
def report_on_paper(read: ReportQueries = Depends(_report)):
    return _paper(report_pdf(read.month()), "Rapport-du-mois")


@router.get("/evolution")
def evolution(read: EvolutionQueries = Depends(_evolution)):
    return read.whole()


@router.get("/evolution.pdf")
def evolution_on_paper(read: EvolutionQueries = Depends(_evolution)):
    return _paper(evolution_pdf(read.whole()), "Evolution")


@router.get("/evolution/results")
def evolution_of_results(section: str | None = SECTION, column: str | None = COLUMN, read: EvolutionQueries = Depends(_evolution)):
    return read.results(None, section, column)


@router.get("/schools/{school_id}/evolution")
def school_evolution(school_id: UUID, read: EvolutionQueries = Depends(_evolution)):
    return read.school(school_id)


@router.get("/schools/{school_id}/evolution.pdf")
def school_evolution_on_paper(school_id: UUID, read: EvolutionQueries = Depends(_evolution)):
    return _paper(evolution_pdf(read.school(school_id)), "Evolution")


@router.get("/schools/{school_id}/evolution/results")
def school_evolution_of_results(school_id: UUID, section: str | None = SECTION, column: str | None = COLUMN, read: EvolutionQueries = Depends(_evolution)):
    return read.results(school_id, section, column)


@router.get("/schools/{school_id}/classes/{class_id}/pupils")
def pupils_of_a_class(school_id: UUID, class_id: UUID, read: PupilQueries = Depends(_pupils)):
    return read.of_class(school_id, class_id)


@router.get("/schools/{school_id}/pupils")
def pupils_by_name(school_id: UUID, q: str = Query("", max_length=80), read: PupilQueries = Depends(_pupils)):
    return read.named(school_id, q)


@router.get("/schools/{school_id}/pupils/{student_id}")
def one_pupil(school_id: UUID, student_id: UUID, read: PupilQueries = Depends(_pupils)):
    return read.one(school_id, student_id)


# ----------------------------------------------------------------------------------------------------------------- the alerts
class PushInput(BaseModel):
    token: str = Field(min_length=20, max_length=4096)


@router.get("/alerts")
def alerts(actor: OrganisationActor = Depends(require_organisation_actor), services: AppServices = Depends(get_services)):
    with services.platform_db.platform_transaction() as conn:
        return SignalQueries(PostgresSignalDesk(conn), actor).mine(school_now().date())


@router.post("/alerts/seen", status_code=204)
def alerts_seen(actor: OrganisationActor = Depends(require_organisation_actor), services: AppServices = Depends(get_services)):
    with services.platform_db.platform_transaction() as conn:
        SeenHandler(PostgresSignalDesk(conn), actor)()


def _phones(conn, services: AppServices) -> DeviceHandler:
    box = cipher(services.settings, PUSH_TOKEN)
    return DeviceHandler(PostgresSignalDesk(conn), lambda token, device_id: box.encrypt(token, owner=device_id), token_hash)


@router.get("/push")
def push_config(_: OrganisationActor = Depends(require_organisation_actor), services: AppServices = Depends(get_services)):
    return public_push_config(services.settings)


@router.put("/push", status_code=204)
def accept_push(body: PushInput, _: OrganisationActor = Depends(require_organisation_actor), session: str = Depends(current_session), services: AppServices = Depends(get_services)):
    if public_push_config(services.settings)["provider"] == "disabled":
        raise HTTPException(409, "Les notifications ne sont pas encore ouvertes. Vos alertes restent visibles ici.")
    with services.platform_db.platform_transaction() as conn:
        _phones(conn, services).accept(session, body.token)


@router.delete("/push", status_code=204)
def silence(_: OrganisationActor = Depends(require_organisation_actor), session: str = Depends(current_session), services: AppServices = Depends(get_services)):
    with services.platform_db.platform_transaction() as conn:
        _phones(conn, services).silence(session)
