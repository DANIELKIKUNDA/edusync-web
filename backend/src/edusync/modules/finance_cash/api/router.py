from contextlib import contextmanager
from decimal import Decimal
from uuid import UUID
from fastapi import APIRouter,Depends,HTTPException,Query
from pydantic import BaseModel,Field
from sqlalchemy.exc import IntegrityError
from edusync.adapters.postgres_cash_operations import PostgresCorrectionLedger,PostgresExpenseLedger,PostgresSchoolDay,SupervisionCashNotice,school_name
from edusync.adapters.postgres_cash_sessions import PlatformUserNames,PostgresSessionLedger,PostgresSessionReader,SupervisionClosingNotice
from edusync.adapters.postgres_checkout_tender import PostgresAuditTrail
from edusync.modules.finance_cash.application.correct_payment import ReassignPayment,ReassignPaymentHandler,ReversePayment,ReversePaymentHandler
from edusync.modules.finance_cash.application.record_expense import RecordExpenseHandler
from edusync.modules.finance_cash.application.school_day import CloseSchoolDayHandler,ReopenSchoolDayHandler,SchoolDays,day_meant
from edusync.modules.finance_cash.domain.correction import Corrector,NotFound,SupervisorRequired
from edusync.modules.finance_cash.domain.expense import Expense
from edusync.modules.finance_cash.application.session_commands import CloseSession,CloseSessionHandler,OpenSession,OpenSessionHandler
from edusync.modules.finance_cash.application.session_queries import CashSessions,journal_totals
from edusync.modules.finance_cash.domain.session import NotYourSession,SecondSessionToday,SessionNotFound,add_up
from edusync.bootstrap.dependencies import require_school_actor,get_services
from edusync.bootstrap.services import AppServices
from edusync.shared.application.context import ActorContext
from fastapi import Header as _HeaderE
from edusync.adapters.postgres_idempotency import PostgresIdempotencyRepository
from edusync.shared.application.idempotency import IdempotencyConflict,IdempotencyInProgress,IdempotentExecutor
router=APIRouter(tags=['Centre financier · Caisse'])
def need(a,c):
 try:a.require(c)
 except PermissionError as e:raise HTTPException(403,str(e))
@contextmanager
def _sessions(services,actor):
 """The queries on the cash sessions, in one transaction."""
 with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as c:
  yield c,CashSessions(PostgresSessionReader(c,actor.school_id),PlatformUserNames(services.platform_db),actor.membership_id,'finance.cash.other.read' in actor.permissions)
@contextmanager
def _refusals():
 try:yield
 except (SessionNotFound,NotFound) as e:raise HTTPException(404,str(e)) from e
 except (NotYourSession,SupervisorRequired) as e:raise HTTPException(403,str(e)) from e
 except SecondSessionToday as e:raise HTTPException(409,{'code':'REOPEN_SAME_DAY','message':str(e)}) from e
 except (ValueError,IdempotencyConflict,IdempotencyInProgress) as e:raise HTTPException(409,str(e)) from e
@router.get('/current')
def current(actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
 need(actor,'finance.cash.read')
 with _sessions(services,actor) as (_,sessions):return {'session':sessions.current()}
class OpenBody(BaseModel):
 opening_cdf:Decimal=Field(default=0,ge=0);opening_usd:Decimal=Field(default=0,ge=0)
 confirm_reopen:bool=False      # 2026-11-27: « Vous avez déjà clôturé votre caisse aujourd'hui… Ouvrir une 2e caisse ? »
@router.post('/open')
def open_cash(b:OpenBody,actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
 need(actor,'finance.cash.open')
 from edusync.shared.infrastructure.replay import is_replay,made_at
 command=OpenSession({'CDF':b.opening_cdf,'USD':b.opening_usd},b.confirm_reopen,is_replay(),made_at())
 with _refusals(),services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as c:return OpenSessionHandler(PostgresSessionLedger(c,actor))(command)
class CloseBody(BaseModel): counted_cdf:Decimal=Field(ge=0);counted_usd:Decimal=Field(ge=0);note:str|None=Field(default=None,max_length=500)
@router.post('/close')
def close_cash(b:CloseBody,actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
 need(actor,'finance.cash.close')
 command=CloseSession({'CDF':b.counted_cdf,'USD':b.counted_usd},b.note)
 with _refusals(),services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as c:
  return CloseSessionHandler(PostgresSessionLedger(c,actor),PostgresSessionReader(c,actor.school_id),SupervisionClosingNotice(c,services,actor))(command)
@router.get('/history')
def history(day:str|None=Query(None),actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
 need(actor,'finance.cash.read');wanted=_day(day)
 with _sessions(services,actor) as (_,sessions):return {'items':sessions.history(wanted)}
@router.get('/day-summary')
def day_summary(day:str|None=Query(None),actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
 need(actor,'finance.cash.other.read');wanted=_day(day)
 with _sessions(services,actor) as (_,sessions):return {'business_date':day,**sessions.day_summary(wanted)}
@router.get('/{session_id}/journal')
def journal(session_id:UUID,actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
 need(actor,'finance.cash.read')
 with _refusals(),_sessions(services,actor) as (_,sessions):return sessions.journal(session_id)
# « Entrées du jour » de la caisse, par type de frais (propriétaire, 29/11/2026).
@router.get('/{session_id}/by-fee')
def session_by_fee(session_id:UUID,actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
 need(actor,'finance.cash.read')
 with _refusals(),_sessions(services,actor) as (_,sessions):return {'items':sessions.by_fee(session_id)}

# ---------------------------------------------------------------- N3-B (Desktop parity, owner decision 2026-10-15)
import json as _json
from datetime import date as _date
from io import BytesIO as _BytesIO
from fastapi import Header as _Header
from fastapi.responses import StreamingResponse as _Stream
from edusync.modules.finance_cash.application.documents import cash_journal_pdf,daily_report_pdf
from edusync.modules.documents.application.object_store import archive_generated_tx
def _day(v):
 try:return _date.fromisoformat(v) if v else None
 except ValueError as e:raise HTTPException(422,'Date invalide') from e
from edusync.modules.documents.application.letterhead import load_school_identity
@contextmanager
def _clash(message):
 """Two identical requests at the same moment: the database keeps the first one."""
 try:yield
 except IntegrityError as e:raise HTTPException(409,message) from e
def _once(c,actor,key,operation,payload,status,run):
 """An operation prepared offline is replayed by the device with its Idempotency-Key: the replay after a lost answer returns
 the first result instead of doing it twice (owner, 2026-10-31 and 2026-12-06). Without a key: done as asked."""
 key=(key or '').strip()
 if not key:return run()
 if len(key)>180:raise HTTPException(400,'Idempotency-Key trop longue')
 return IdempotentExecutor(PostgresIdempotencyRepository(c)).execute(scope_key=str(actor.school_id),idempotency_key=key,operation=operation,payload=payload,
   school_id=str(actor.school_id),actor_user_id=str(actor.user_id),action=lambda:(status,_json.loads(_json.dumps(run(),default=str)))).body
def _tx(services,actor):return services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id)
def _days(c,services,actor):return SchoolDays(PostgresSchoolDay(c,actor),PlatformUserNames(services.platform_db))

class ExpenseBody(BaseModel):
 category:str=Field(min_length=1,max_length=80);amount:Decimal=Field(gt=0,max_digits=18,decimal_places=2);currency:str=Field(pattern='^(CDF|USD)$')
 reason:str=Field(min_length=3,max_length=500);reference:str|None=Field(default=None,max_length=80)
 fee_type_id:UUID|None=None   # « pris dans les frais de… » (owner, 2026-11-22); empty = not specified
@router.get('/expense-sources')
def expense_sources(actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
 """Same right as recording the expense: the cashier does not need the settings to choose « Frais de l'État »."""
 need(actor,'finance.cash.expense.create')
 with _tx(services,actor) as c:return PostgresExpenseLedger(c,actor).sources()
@router.post('/expenses',status_code=201)
def record_expense(b:ExpenseBody,idempotency_key:str|None=_HeaderE(None,alias='Idempotency-Key'),actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
 """G-CAI-1 — an expense in the cashier's open session (category, reason >= 3, refused on a closed day)."""
 need(actor,'finance.cash.expense.create')
 with _refusals(),_tx(services,actor) as c:
  def run():
   expense=Expense.of(b.category,b.amount,b.currency,b.reason,b.reference,fee_type_id=b.fee_type_id)
   return RecordExpenseHandler(PostgresExpenseLedger(c,actor),PostgresAuditTrail(c,actor))(expense)
  return _once(c,actor,idempotency_key,'FINANCE_CASH_EXPENSE',b.model_dump(mode='json'),201,run)

class ReversalBody(BaseModel):
 reversal_type:str=Field(pattern='^(ANNULATION|REMBOURSEMENT)$');reason:str=Field(min_length=3,max_length=500)
@router.post('/payments/{payment_id}/reverse')
def reverse_payment(payment_id:UUID,b:ReversalBody,idempotency_key:str|None=_HeaderE(None,alias='Idempotency-Key'),actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
 """G-REV-1 — append-only counter-operation. Own payment in an open session: cashier; any other payment or a closed
 session: superior authority (GESTIONNAIRE)."""
 can_own='finance.payments.reverse' in actor.permissions;can_sup='finance.payments.reverse.supervisor' in actor.permissions
 if not (can_own or can_sup):need(actor,'finance.payments.reverse')
 with _refusals(),_clash("Ce paiement a déjà fait l'objet d'une contre-opération"),_tx(services,actor) as c:
  handler=ReversePaymentHandler(PostgresCorrectionLedger(c,actor),PostgresAuditTrail(c,actor),SupervisionCashNotice(c,services,actor),Corrector(actor.user_id,actor.membership_id,can_own,can_sup))
  return _once(c,actor,idempotency_key,'FINANCE_REVERSE_PAYMENT',{**b.model_dump(mode='json'),'payment_id':str(payment_id)},200,lambda:handler(ReversePayment(payment_id,b.reversal_type,b.reason)))

class ReassignBody(BaseModel):
 to_enrollment_id:UUID;charge_ids:list[UUID]=Field(min_length=1,max_length=40);reason:str=Field(min_length=5,max_length=500)
@router.post('/payments/{payment_id}/reassign')
def reassign_payment(payment_id:UUID,b:ReassignBody,actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
 """« Corriger l'élève d'un paiement » (owner, 2026-12-12). The cashier corrects her own payments; with the supervisor right
 (gestionnaire), any payment. Online only."""
 need(actor,'finance.payments.reassign');can_sup='finance.payments.reverse.supervisor' in actor.permissions
 with _refusals(),_clash("Ce paiement a déjà été annulé ou corrigé"),_tx(services,actor) as c:
  handler=ReassignPaymentHandler(PostgresCorrectionLedger(c,actor),PostgresAuditTrail(c,actor),Corrector(actor.user_id,actor.membership_id,True,can_sup))
  return handler(ReassignPayment(payment_id,b.to_enrollment_id,tuple(b.charge_ids),b.reason))

@router.get('/day')
def school_day(day:str|None=Query(None),actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
 """School cash day (Desktop cash_day_summary): status, totals per currency, operations, closure snapshots."""
 if 'finance.cash.day.close' not in actor.permissions:need(actor,'finance.cash.other.read')
 wanted=_day(day)
 with _tx(services,actor) as c:return _days(c,services,actor).report(wanted)
@router.post('/day/close')
def close_school_day(idempotency_key:str|None=_HeaderE(None,alias='Idempotency-Key'),actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
 """G-CAI-3/4 — global closure of the school's cash day (Desktop close_cash_day), individual sessions kept.
 Owner 2026-12-06: a closure PREPARED offline is replayed by the outbox with its Idempotency-Key and the moment it was
 really made (X-EduSync-Made-At, same rule as the cash sessions): a closure decided yesterday evening and sent this morning
 closes YESTERDAY, once."""
 need(actor,'finance.cash.day.close')
 from edusync.shared.infrastructure.replay import is_replay,made_at
 with _refusals(),_tx(services,actor) as c:
  day=PostgresSchoolDay(c,actor);target=day_meant(day,made_at() if is_replay() else None)
  handler=CloseSchoolDayHandler(day,day,PostgresAuditTrail(c,actor),SupervisionCashNotice(c,services,actor),actor.school_id)
  return _once(c,actor,idempotency_key,'FINANCE_CLOSE_CASH_DAY',{'day':str(target) if target else None},200,lambda:handler(target))
class ReopenBody(BaseModel):reason:str=Field(min_length=5,max_length=500)
@router.post('/day/reopen')
def reopen_school_day(b:ReopenBody,actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
 """G-CAI-2 — Desktop reopen_cash_day: today's closed day, explicit reason, audited."""
 need(actor,'finance.cash.reopen')
 with _refusals(),_tx(services,actor) as c:
  day=PostgresSchoolDay(c,actor);return ReopenSchoolDayHandler(day,day,PostgresAuditTrail(c,actor),actor.school_id)(b.reason)

@router.get('/day/journal.pdf')
def day_journal_pdf(day:str|None=Query(None),actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
 """G-DOC-3 — Desktop export_cash_journal_pdf for the school's day."""
 need(actor,'finance.cash.journal.export');need(actor,'finance.cash.other.read');wanted=_day(day)
 with _tx(services,actor) as c:
  r=_days(c,services,actor).report(wanted);name=school_name(c,actor.school_id);school=load_school_identity(c,actor.school_id)
 data=cash_journal_pdf(school_name=name,report=r,school=school)
 archive_generated_tx(services,actor,data=data,fmt='PDF',required_capability='finance.cash.journal.export',document_code='finance.cash.journal',title=f"Journal de caisse du {r['day']}",file_name=f"journal_caisse_{r['day']}.pdf")
 return _Stream(_BytesIO(data),media_type='application/pdf',headers={'Content-Disposition':f'inline; filename="journal_caisse_{r["day"]}.pdf"'})
@router.get('/day/report-preview')
def day_report_preview(day: str | None = Query(None), actor: ActorContext = Depends(require_school_actor),
                       services: AppServices = Depends(get_services)):
    need(actor, 'finance.reports.daily.generate')
    wanted = _day(day)
    with _tx(services, actor) as c:
        return _days(c, services, actor).preview(wanted)


@router.get('/day/report.pdf')
def day_report_pdf(day:str|None=Query(None),preview:bool=Query(False),actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
 """G-DOC-3 — Daily financial report. Preview is transient; an official generation is archived."""
 need(actor,'finance.reports.daily.generate');wanted=_day(day)
 with _tx(services,actor) as c:
  r=_days(c,services,actor).report(wanted);name=school_name(c,actor.school_id);school=load_school_identity(c,actor.school_id)
 me=PlatformUserNames(services.platform_db).find({actor.user_id}).get(str(actor.user_id))
 data=daily_report_pdf(school_name=name,report=r,prepared_by=me,school=school)
 if not preview:
  archive_generated_tx(services,actor,data=data,fmt='PDF',required_capability='finance.reports.daily.generate',document_code='finance.reports.daily',title=f"Rapport financier journalier du {r['day']}",file_name=f"rapport_journalier_{r['day']}.pdf")
 return _Stream(_BytesIO(data),media_type='application/pdf',headers={'Content-Disposition':f'inline; filename="rapport_journalier_{r["day"]}.pdf"','X-EduSync-Preview':'1' if preview else '0'})


# ---------------------------------------------------------------- 2026-10-25 — owner: « voir les caisses passées et exporter la caisse »
# (Desktop CashPage: day by day navigation, journal PDF). A cashier sees and exports HIS sessions; finance.cash.other.read
# extends to every cashier of the school. Read-only: nothing here changes a session.
from edusync.modules.finance_cash.application.documents import session_journal_xlsx as _session_xlsx, sessions_xlsx as _sessions_xlsx


def _period(start, end):
    a, z = _day(start), _day(end)
    z = z or _date.today(); a = a or z.replace(day=1)
    if a > z: raise HTTPException(422, 'La date de début doit précéder la date de fin')
    if (z - a).days > 366: raise HTTPException(422, 'Période trop longue : un an au maximum')
    return a, z


@router.get('/sessions')
def sessions_history(start: str | None = Query(None), end: str | None = Query(None), status: str | None = Query(None, pattern='^(OPEN|CLOSED)$'),
                     membership_id: UUID | None = None, limit: int = Query(31, ge=1, le=200), offset: int = Query(0, ge=0),
                     actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services)):
    need(actor, 'finance.cash.read')
    a, z = _period(start, end)
    with _sessions(services, actor) as (_, sessions):
        total, items = sessions.page(a, z, status=status, membership_id=membership_id, limit=limit, offset=offset)
    tot = {cur: {k: str(v) for k, v in t.items()} for cur, t in add_up(items, ('receipts', 'expenses', 'reversals', 'expected_cash')).items()}
    return {'start': a.isoformat(), 'end': z.isoformat(), 'total': total, 'items': items, 'page_totals': tot, 'all_cashiers': 'finance.cash.other.read' in actor.permissions}


@router.get('/sessions.xlsx')
def sessions_history_xlsx(start: str | None = Query(None), end: str | None = Query(None), status: str | None = Query(None, pattern='^(OPEN|CLOSED)$'),
                          membership_id: UUID | None = None, actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services)):
    need(actor, 'finance.cash.read'); need(actor, 'finance.cash.journal.export')
    a, z = _period(start, end)
    with _sessions(services, actor) as (c, sessions):
        _, items = sessions.page(a, z, status=status, membership_id=membership_id, limit=200, offset=0); name = school_name(c, actor.school_id)
        data = _sessions_xlsx(school_name=name, start=a.isoformat(), end=z.isoformat(), sessions=items)
    archive_generated_tx(services, actor, data=data, fmt='XLSX', required_capability='finance.cash.journal.export', document_code='finance.cash.sessions',
                         title=f"Historique des caisses du {a} au {z}", file_name=f"caisses_{a}_{z}.xlsx")
    return _Stream(_BytesIO(data), media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet', headers={'Content-Disposition': f'attachment; filename="caisses_{a}_{z}.xlsx"'})


@router.get('/{session_id}/journal.pdf')
def session_journal_pdf(session_id: UUID, actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services)):
    need(actor, 'finance.cash.read'); need(actor, 'finance.cash.journal.export')
    with _refusals(), _sessions(services, actor) as (c, sessions):
        (session, ops), name = sessions.export(session_id), school_name(c, actor.school_id)
        school = load_school_identity(c, actor.school_id)
    day = str(session['business_date'])
    report = {'day': day, 'closed': session['status'] == 'CLOSED', 'totals': journal_totals(session), 'operations': [{**o, 'user_name': o.get('user_name') or session['cashier_name']} for o in ops]}
    data = cash_journal_pdf(school_name=name, report=report, title=f"JOURNAL DE CAISSE — {session['cashier_name']} — {day}", school=school)
    archive_generated_tx(services, actor, data=data, fmt='PDF', required_capability='finance.cash.journal.export', document_code='finance.cash.session_journal',
                         title=f"Journal de caisse de {session['cashier_name']} du {day}", file_name=f"journal_caisse_{day}.pdf")
    return _Stream(_BytesIO(data), media_type='application/pdf', headers={'Content-Disposition': f'inline; filename="journal_caisse_{day}.pdf"'})


@router.get('/{session_id}/journal.xlsx')
def session_journal_xlsx_route(session_id: UUID, actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services)):
    need(actor, 'finance.cash.read'); need(actor, 'finance.cash.journal.export')
    with _refusals(), _sessions(services, actor) as (c, sessions):
        (session, ops), name = sessions.export(session_id), school_name(c, actor.school_id)
    day = str(session['business_date'])
    data = _session_xlsx(school_name=name, session=session, cashier=session['cashier_name'], operations=ops)
    archive_generated_tx(services, actor, data=data, fmt='XLSX', required_capability='finance.cash.journal.export', document_code='finance.cash.session_journal',
                         title=f"Journal de caisse de {session['cashier_name']} du {day}", file_name=f"journal_caisse_{day}.xlsx")
    return _Stream(_BytesIO(data), media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet', headers={'Content-Disposition': f'attachment; filename="journal_caisse_{day}.xlsx"'})
