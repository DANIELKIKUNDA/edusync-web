"""Financial reports: HTTP only. Rules in domain/, commands and queries in application/, SQL in the adapters."""
import json
import re
from datetime import date
from io import BytesIO
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from fastapi.responses import Response, StreamingResponse
from pydantic import BaseModel, Field

from edusync.adapters.postgres_checkout_tender import PostgresAuditTrail
from edusync.adapters.postgres_periodic_reports import PostgresPeriodicReportsRepository
from edusync.adapters.postgres_report_desk import OfficialPdfArchive, PostgresReportHistory, PostgresReportRegister, PostgresReportTemplates, people_names
from edusync.adapters.postgres_schooling_parity import PostgresSchoolingParityRepository
from edusync.bootstrap.dependencies import get_services, require_school_actor
from edusync.bootstrap.services import AppServices
from edusync.adapters.postgres_school_identity import load_school_identity
from edusync.adapters.document_archive import archive_generated_tx
from edusync.modules.documents.domain.files import school_wide_capabilities
from edusync.adapters.documents.periodic_report import periodic_report_pdf, periodic_report_xlsx, student_account_pdf
from edusync.modules.finance_reports.application.periodic import IssueReport, IssueReportHandler, PeriodicReportQuery, name_cashiers, report_history, whole_school
from edusync.modules.finance_reports.application import accounts
from edusync.modules.finance_reports.application.templates import CreateTemplateHandler, TemplateQueries
from edusync.modules.finance_reports.domain.models import period_bounds
from edusync.modules.finance_reports.domain.periodic import PERIOD_LABELS, REPORT_PROFILES
from edusync.shared.application.context import ActorContext
from edusync.shared.infrastructure.object_storage import ObjectStorageError
from edusync.shared.infrastructure.school_time import school_now

router=APIRouter(tags=['Centre financier · Rapports'])
def need(a,c):
 try:a.require(c)
 except PermissionError as e:raise HTTPException(403,str(e))
 # This router's periodic/analysis/account repositories currently accept school_id,
 # not the actor's section scopes. A section-bound grant must NEVER silently
 # become school-wide access. Fail closed until each query supports section filters.
 if c.startswith('finance.') or c.startswith('students.account.'):
  scopes=a.scopes_for(c)
  if not any(scope_type=='SCHOOL' for scope_type,_ in scopes):
   raise HTTPException(403,'Rapport financier indisponible pour ce périmètre de section')


@router.get('/templates')
def templates(actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services)):
    need(actor,'finance.reports.history.read')
    with services.tenant_db.tenant_transaction(school_id=actor.school_id, user_id=actor.user_id) as c:
        return {'items': TemplateQueries(PostgresReportTemplates(c, actor)).all()}


class TemplateBody(BaseModel):
    code: str = Field(min_length=2, max_length=50, pattern=r'^[A-Z0-9_]+$')
    label: str = Field(min_length=3, max_length=120)
    description: str | None = Field(default=None, max_length=300)
    scope_mode: str = 'MY_CASH'
    sections: list[str]


@router.post('/templates')
def create_template(b: TemplateBody, actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services)):
    need(actor,'finance.reports.periodic.generate')
    try:
        with services.tenant_db.tenant_transaction(school_id=actor.school_id, user_id=actor.user_id) as c:
            return CreateTemplateHandler(PostgresReportTemplates(c, actor))(b.code, b.label, b.description, b.scope_mode, b.sections)
    except FileExistsError as e:
        raise HTTPException(409, str(e)) from e
    except ValueError as e:
        raise HTTPException(422, str(e)) from e


@router.get('/preview')
def preview(template_code: str, period: str = 'TODAY', start: date | None = None, end: date | None = None, currency: str = Query('CDF', pattern='^(CDF|USD)$'),
            actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services)):
    _need_periodic_scope(actor, 'finance.reports.periodic.generate')
    try:
        a, b = period_bounds(period, school_now().date(), start, end)
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    try:
        with services.tenant_db.tenant_transaction(school_id=actor.school_id, user_id=actor.user_id) as c:
            return TemplateQueries(PostgresReportTemplates(c, actor)).preview(template_code, a, b, currency, may_see_other_cash='finance.cash.other.read' in actor.permissions)
    except LookupError as e:
        raise HTTPException(404, str(e)) from e
    except PermissionError as e:
        raise HTTPException(403, str(e)) from e


# ---------------------------------------------------------------- N3-G — Desktop periodic reports and analyses
def _jsonable(v):
    return json.loads(json.dumps(v, default=str))


@router.get('/profiles')
def report_profiles(actor: ActorContext = Depends(require_school_actor)):
    _need_periodic_scope(actor)
    return {'official_pdf_available': whole_school(actor.scopes_for('finance.reports.periodic.generate')),
            'generated_history_available': ('finance.reports.history.read' in actor.permissions and whole_school(actor.scopes_for('finance.reports.history.read'))),
            'profiles': [{'code': k, **{x: (list(y) if isinstance(y, tuple) else y) for x, y in v.items()}} for k, v in REPORT_PROFILES.items() if k in {'CONSOLIDE','FRAIS_SCOLAIRES','ARTICLES_SCOLAIRES'}],
            'period_types': [{'code': k, 'label': v} for k, v in PERIOD_LABELS.items()]}


def _period(period_type, start, end):
    if period_type not in PERIOD_LABELS:
        raise HTTPException(422, 'Type de période invalide')
    if not start or not end:
        raise HTTPException(422, 'Dates de début et de fin obligatoires')
    return start, end


def _need_periodic_scope(actor, capability='finance.reports.periodic.generate'):
    """Periodic preview is section-aware; official issued reports remain school-wide."""
    try:
        actor.require(capability)
    except PermissionError as exc:
        raise HTTPException(403, str(exc)) from exc
    if not actor.scopes_for(capability):
        raise HTTPException(403, 'Aucun périmètre financier autorisé')


@router.get('/periodic')
def periodic(profile_code: str = 'CONSOLIDE', period_type: str = 'JOURNALIER', start: date | None = None, end: date | None = None,
             actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services)):
    """Desktop financial_report_rows: rows per payment, deposits presented per the payment policy, FC / USD apart."""
    _need_periodic_scope(actor)
    a, b = _period(period_type, start, end)
    try:
        with services.tenant_db.tenant_transaction(school_id=actor.school_id, user_id=actor.user_id) as c:
            return _jsonable(PeriodicReportQuery(PostgresPeriodicReportsRepository(c))(actor.school_id, a, b, profile_code,
                                                                                       scopes=actor.scopes_for('finance.reports.periodic.generate')))
    except ValueError as e:
        raise HTTPException(409, str(e)) from e


class PeriodicPdfBody(BaseModel):
    profile_code: str = 'CONSOLIDE'
    period_type: str = 'JOURNALIER'
    start: date
    end: date


@router.post('/periodic/pdf')
def periodic_pdf(b: PeriodicPdfBody, idempotency_key: str = Header(..., alias='Idempotency-Key'),
                 actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services)):
    """Issue one numbered, archived PDF. Replays return the exact same bytes and number."""
    _need_periodic_scope(actor)
    if not whole_school(actor.scopes_for('finance.reports.periodic.generate')):
        raise HTTPException(403, 'Rapport officiel réservé au périmètre école')
    a, z = _period(b.period_type, b.start, b.end)
    if not re.fullmatch(r'[A-Za-z0-9_-]{20,160}', idempotency_key):
        raise HTTPException(400, 'Idempotency-Key invalide')
    archive = None
    try:
        with services.tenant_db.tenant_transaction(school_id=actor.school_id, user_id=actor.user_id) as c:
            repo, archive = PostgresPeriodicReportsRepository(c), OfficialPdfArchive(c, actor, 'finance.reports.periodic.generate')
            issued = IssueReportHandler(repo, PostgresReportRegister(c, actor, repo), archive, PostgresAuditTrail(c, actor), lambda report, label: periodic_report_pdf(
                school=load_school_identity(c, actor.school_id), report=report, period_type=b.period_type, report_label=label))(
                IssueReport(actor.school_id, actor.user_id, idempotency_key, b.profile_code, b.period_type, a, z))
    except Exception as e:
        if archive:
            archive.undo()
        if isinstance(e, ObjectStorageError):
            raise HTTPException(503, 'Archivage du rapport officiel indisponible : aucun numéro émis') from e
        if isinstance(e, ValueError):
            raise HTTPException(409, str(e)) from e
        raise
    return Response(content=issued.data, media_type='application/pdf',
                    headers={'Content-Disposition': f'inline; filename="rapport_{issued.label}.pdf"', 'X-Report-Number': issued.label,
                             'X-Report-Replayed': 'yes' if issued.replayed else 'no', 'Cache-Control': 'private, no-store'})


@router.get('/periodic.xlsx')
def periodic_xlsx(profile_code: str = 'CONSOLIDE', period_type: str = 'JOURNALIER', start: date | None = None, end: date | None = None,
                  actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services)):
    """Desktop export_periodic_financial_report_xlsx: Excel companion, never consumes an official number."""
    _need_periodic_scope(actor, 'finance.reports.periodic.export'); a, z = _period(period_type, start, end)
    try:
        with services.tenant_db.tenant_transaction(school_id=actor.school_id, user_id=actor.user_id) as c:
            report = PeriodicReportQuery(PostgresPeriodicReportsRepository(c))(actor.school_id, a, z, profile_code,
                                                                               scopes=actor.scopes_for('finance.reports.periodic.export'))
            school = load_school_identity(c, actor.school_id)
    except ValueError as e:
        raise HTTPException(409, str(e)) from e
    return StreamingResponse(BytesIO(periodic_report_xlsx(school=school, report=report, period_type=period_type)),
                   media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet', headers={'Content-Disposition': 'attachment; filename="rapport_periodique.xlsx"'})


@router.get('/generated')
def generated_reports(actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services)):
    _need_periodic_scope(actor, 'finance.reports.history.read')
    if not whole_school(actor.scopes_for('finance.reports.history.read')):
        raise HTTPException(403, 'Historique des rapports sans provenance de section vérifiable')
    with services.tenant_db.tenant_transaction(school_id=actor.school_id, user_id=actor.user_id) as c:
        return {'items': _jsonable(report_history(PostgresReportHistory(c, actor), school_wide_capabilities(actor)))}


@router.get('/analysis/fees')
def analysis_fees(year_id: UUID | None = None, actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services)):
    _need_periodic_scope(actor, 'finance.analysis.by_fee.read')
    with services.tenant_db.tenant_transaction(school_id=actor.school_id, user_id=actor.user_id) as c:
        return {'items': _jsonable(PostgresPeriodicReportsRepository(c).analysis_by_fee_type(actor.school_id, year_id, scopes=actor.scopes_for('finance.analysis.by_fee.read')))}


@router.get('/analysis/cashiers')
def analysis_cashiers(year_id: UUID | None = None, actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services)):
    _need_periodic_scope(actor, 'finance.analysis.by_cashier.read')
    with services.tenant_db.tenant_transaction(school_id=actor.school_id, user_id=actor.user_id) as c:
        items = PostgresPeriodicReportsRepository(c).analysis_by_cashier(actor.school_id, year_id, scopes=actor.scopes_for('finance.analysis.by_cashier.read'))
    return {'items': _jsonable(name_cashiers(items, lambda ids: people_names(services.platform_db, ids), 'Utilisateur inconnu'))}


@router.get('/analysis/advance-funds')
def analysis_advance_funds(year_id: UUID | None = None, actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services)):
    _need_periodic_scope(actor, 'finance.analysis.advance.read')
    with services.tenant_db.tenant_transaction(school_id=actor.school_id, user_id=actor.user_id) as c:
        return {'items': _jsonable(PostgresPeriodicReportsRepository(c).analysis_advance_funds(actor.school_id, year_id, scopes=actor.scopes_for('finance.analysis.advance.read')))}


@router.get('/historical-status')
def historical_status(currency: str = Query('CDF', pattern='^(CDF|USD)$'), year_id: UUID | None = None,
                      actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services)):
    """Desktop historical_recovery_status: makes an empty recovery view actionable (ready / to verify / posted)."""
    need(actor, 'finance.recovery.monthly.read')
    with services.tenant_db.tenant_transaction(school_id=actor.school_id, user_id=actor.user_id) as c:
        return PostgresPeriodicReportsRepository(c).historical_recovery_status(actor.school_id, year_id=year_id, currency=currency)


@router.get('/students/accounts')
def year_accounts(year_id: UUID, actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services)):
    """Every pupil's months for the year, as « Compte de l'élève » shows them, for the device's copy (31/12/2026)."""
    _need_periodic_scope(actor, 'students.account.read')
    with services.tenant_db.tenant_transaction(school_id=actor.school_id, user_id=actor.user_id) as c:
        return accounts.year_accounts(PostgresPeriodicReportsRepository(c), school_id=actor.school_id, year_id=year_id,
                                      scopes=actor.scopes_for('students.account.read'))


@router.get('/students/{student_id}/account')
def student_account(student_id: UUID, actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services)):
    _need_periodic_scope(actor, 'students.account.read')
    try:
        with services.tenant_db.tenant_transaction(school_id=actor.school_id, user_id=actor.user_id) as c:
            return _jsonable(PostgresPeriodicReportsRepository(c).student_account(actor.school_id, student_id, scopes=actor.scopes_for('students.account.read')))
    except LookupError as e:
        raise HTTPException(404, str(e)) from e


@router.get('/students/{student_id}/account.pdf')
def student_account_pdf_route(student_id: UUID, actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services)):
    """G-DOC-2 — Desktop export_student_account_pdf."""
    _need_periodic_scope(actor, 'students.account.export')
    try:
        with services.tenant_db.tenant_transaction(school_id=actor.school_id, user_id=actor.user_id) as c:
            acc = PostgresPeriodicReportsRepository(c).student_account(actor.school_id, student_id, scopes=actor.scopes_for('students.account.export'))
            school = load_school_identity(c, actor.school_id)
    except LookupError as e:
        raise HTTPException(404, str(e)) from e
    data = student_account_pdf(school=school, account=acc)
    mat = acc['student'].get('matricule') or 'eleve'
    archive_generated_tx(services, actor, data=data, fmt='PDF', required_capability='students.account.export', document_code='students.account',
                         title=f"Relevé du compte élève {mat}", file_name=f"releve_{mat}.pdf")
    return StreamingResponse(BytesIO(data), media_type='application/pdf', headers={'Content-Disposition': 'inline; filename="releve_compte_eleve.pdf"'})


@router.get('/product-sales')
def product_sales(start: date, end: date, actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services)):
    """N3-H / G-ART-1 — Desktop product_sales_report: sales of the period, cashier, totals per currency (reversed sales flagged)."""
    _need_periodic_scope(actor, 'finance.products.sales_report.read')
    try:
        with services.tenant_db.tenant_transaction(school_id=actor.school_id, user_id=actor.user_id) as c:
            out = PostgresSchoolingParityRepository(c).product_sales_report(actor.school_id, start_date=start, end_date=end, scopes=actor.scopes_for('finance.products.sales_report.read'))
    except ValueError as e:
        raise HTTPException(409, str(e)) from e
    name_cashiers(out['rows'], lambda ids: people_names(services.platform_db, ids), '—')
    return _jsonable(out)
