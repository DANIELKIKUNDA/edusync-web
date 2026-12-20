from contextlib import contextmanager
from decimal import Decimal
from uuid import UUID
from fastapi import APIRouter,Depends,HTTPException,Query
from pydantic import BaseModel,Field
from sqlalchemy.exc import IntegrityError
from sqlalchemy import text
from edusync.adapters.postgres_cash_integrity import PostgresCashIntegrityRepository,SupervisorRequired
from edusync.adapters.postgres_cash_sessions import PlatformUserNames,PostgresSessionLedger,PostgresSessionReader,SupervisionClosingNotice
from edusync.modules.finance_cash.application.session_commands import CloseSession,CloseSessionHandler,OpenSession,OpenSessionHandler
from edusync.modules.finance_cash.application.session_queries import CashSessions,journal_totals,with_names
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
 except SessionNotFound as e:raise HTTPException(404,str(e)) from e
 except NotYourSession as e:raise HTTPException(403,str(e)) from e
 except SecondSessionToday as e:raise HTTPException(409,{'code':'REOPEN_SAME_DAY','message':str(e)}) from e
 except ValueError as e:raise HTTPException(409,str(e)) from e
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
def _audit(c,actor,action,entity_type,entity_id,old,new,reason=None):
 c.execute(text("""INSERT INTO audit_events(school_id,actor_user_id,membership_id,action,entity_type,entity_id,source,old_json,new_json)
  VALUES(:sid,:uid,:mid,:a,:et,:eid,'WEB',CAST(:o AS jsonb),CAST(:n AS jsonb))"""),{'sid':str(actor.school_id),'uid':str(actor.user_id),'mid':str(actor.membership_id),
  'a':action,'et':entity_type,'eid':str(entity_id),'o':_json.dumps(old,default=str) if old is not None else None,'n':_json.dumps({**(new or {}),**({'reason':reason} if reason else {})},default=str)})
def _names(services,ops):return with_names(ops,PlatformUserNames(services.platform_db))
def _day(v):
 try:return _date.fromisoformat(v) if v else None
 except ValueError as e:raise HTTPException(422,'Date invalide') from e
def _report(c,actor,day):
 ci=PostgresCashIntegrityRepository(c);return ci.day_report(actor.school_id,_day(day) or ci.today())
from edusync.modules.documents.application.letterhead import load_school_identity
def _school_name(c,sid):return c.execute(text("SELECT name FROM schools WHERE id=:s"),{'s':str(sid)}).scalar_one_or_none() or 'École'

class ExpenseBody(BaseModel):
 category:str=Field(min_length=1,max_length=80);amount:Decimal=Field(gt=0,max_digits=18,decimal_places=2);currency:str=Field(pattern='^(CDF|USD)$')
 reason:str=Field(min_length=3,max_length=500);reference:str|None=Field(default=None,max_length=80)
 fee_type_id:UUID|None=None   # « pris dans les frais de… » (owner, 2026-11-22); empty = not specified
@router.get('/expense-sources')
def expense_sources(actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
 """The fees an expense may be taken from (owner, 2026-11-22). Same right as recording the expense: the cashier does
 not need the settings to choose « Frais de l'État »."""
 need(actor,'finance.cash.expense.create')
 from sqlalchemy import text as _t
 with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as c:
  rows=c.execute(_t("SELECT id,code,label FROM fee_types WHERE school_id=:s AND enabled ORDER BY regulatory DESC,label"),{'s':actor.school_id}).mappings().all()
 return [{'id':str(x['id']),'code':x['code'],'label':x['label']} for x in rows]
@router.post('/expenses',status_code=201)
def record_expense(b:ExpenseBody,idempotency_key:str|None=_HeaderE(None,alias='Idempotency-Key'),actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
 """G-CAI-1 — Desktop record_expense (category, reason >= 3, refused on a closed day), in the cashier's open session.
 2026-10-31: an expense is recorded offline and replayed by the device with its Idempotency-Key — a replay after a lost
 answer returns the first expense instead of recording it twice (the cash would be wrong). Without a key: unchanged."""
 need(actor,'finance.cash.expense.create')
 key=(idempotency_key or '').strip()
 if len(key)>180:raise HTTPException(400,'Idempotency-Key trop longue')
 try:
  with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as c:
   def run():
    out=PostgresCashIntegrityRepository(c).record_expense(actor.school_id,user_id=actor.user_id,membership_id=actor.membership_id,category=b.category,amount=b.amount,currency=b.currency,reason=b.reason,reference=b.reference,fee_type_id=b.fee_type_id)
    _audit(c,actor,'RECORD_EXPENSE','CashExpense',out['id'],None,out);return out
   if not key:return run()
   return IdempotentExecutor(PostgresIdempotencyRepository(c)).execute(scope_key=str(actor.school_id),idempotency_key=key,operation='FINANCE_CASH_EXPENSE',
     payload=b.model_dump(mode='json'),school_id=str(actor.school_id),actor_user_id=str(actor.user_id),action=lambda:(201,_jsonable_out(run()))).body
 except (IdempotencyConflict,IdempotencyInProgress) as e:raise HTTPException(409,str(e)) from e
 except ValueError as e:raise HTTPException(409,str(e)) from e
def _jsonable_out(out:dict)->dict:
 return {k:(v if isinstance(v,(int,float,str,bool)) or v is None else str(v)) for k,v in out.items()}

class ReversalBody(BaseModel):
 reversal_type:str=Field(pattern='^(ANNULATION|REMBOURSEMENT)$');reason:str=Field(min_length=3,max_length=500)
@router.post('/payments/{payment_id}/reverse')
def reverse_payment(payment_id:UUID,b:ReversalBody,idempotency_key:str|None=_HeaderE(None,alias='Idempotency-Key'),actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
 """G-REV-1 — Desktop reverse_payment as an append-only counter-operation. Own payment in an open session: cashier;
 any other payment or a closed session: superior authority (GESTIONNAIRE)."""
 can_own='finance.payments.reverse' in actor.permissions;can_sup='finance.payments.reverse.supervisor' in actor.permissions
 if not (can_own or can_sup):need(actor,'finance.payments.reverse')
 try:
  with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as c:
   def run():
    out=PostgresCashIntegrityRepository(c).reverse_payment(actor.school_id,payment_id,user_id=actor.user_id,membership_id=actor.membership_id,reversal_type=b.reversal_type,reason=b.reason,can_own=can_own,can_supervisor=can_sup)
    old=out.pop('old');_audit(c,actor,f'PAYMENT_{b.reversal_type}','FinancePayment',payment_id,old,{'status':out['status'],'reversal_id':out['id'],'authority':out['authority']},reason=b.reason)
    from edusync.modules.alerts.application.school_alerts import payment_reversed
    name=c.execute(text("SELECT coalesce(nullif(trim(full_name),''),email) FROM users WHERE id=:u"),{'u':str(actor.user_id)}).scalar() or 'un membre'
    payment_reversed(c,services=services,school_id=actor.school_id,receipt=out.get('receipt_number'),amount=out.get('amount'),currency=out.get('currency') or 'CDF',kind=b.reversal_type,reason=b.reason,actor_name=name,actor_user_id=actor.user_id,reversal_id=out['id'])
    return out
   # Owner 2026-12-06: a reversal PREPARED offline is replayed with its Idempotency-Key — the replay after a lost answer returns
   # the first counter-operation; a second reversal of the same receipt stays refused (unique counter-operation).
   key=(idempotency_key or '').strip()
   if not key:return run()
   if len(key)>180:raise HTTPException(400,'Idempotency-Key trop longue')
   return IdempotentExecutor(PostgresIdempotencyRepository(c)).execute(scope_key=str(actor.school_id),idempotency_key=key,operation='FINANCE_REVERSE_PAYMENT',
     payload={**b.model_dump(mode='json'),'payment_id':str(payment_id)},school_id=str(actor.school_id),actor_user_id=str(actor.user_id),action=lambda:(200,_jsonable_out(run()))).body
 except SupervisorRequired as e:raise HTTPException(403,str(e)) from e
 except LookupError as e:raise HTTPException(404,str(e)) from e
 except ValueError as e:raise HTTPException(409,str(e)) from e
 except (IdempotencyConflict,IdempotencyInProgress) as e:raise HTTPException(409,str(e)) from e
 except IntegrityError as e:raise HTTPException(409,"Ce paiement a déjà fait l'objet d'une contre-opération") from e

class ReassignBody(BaseModel):
 to_enrollment_id:UUID;charge_ids:list[UUID]=Field(min_length=1,max_length=40);reason:str=Field(min_length=5,max_length=500)
@router.post('/payments/{payment_id}/reassign')
def reassign_payment(payment_id:UUID,b:ReassignBody,actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
 """« Corriger l'élève d'un paiement » (owner, 2026-12-12): same date, same cash session, same amount — the day's totals do
 not move. The cashier corrects her own payments; with the supervisor right (gestionnaire), any payment. Online only."""
 need(actor,'finance.payments.reassign');can_sup='finance.payments.reverse.supervisor' in actor.permissions
 try:
  with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as c:
   out=PostgresCashIntegrityRepository(c).reassign_payment(actor.school_id,payment_id,user_id=actor.user_id,to_enrollment_id=b.to_enrollment_id,charge_ids=b.charge_ids,reason=b.reason,can_supervisor=can_sup)
   old=out.pop('old');_audit(c,actor,'PAYMENT_REASSIGNED','FinancePayment',payment_id,old,{'new_payment_id':out['new_payment_id'],'new_receipt':out['new_receipt'],'to_enrollment_id':str(b.to_enrollment_id),'authority':out['authority']},reason=b.reason)
   return out
 except SupervisorRequired as e:raise HTTPException(403,str(e)) from e
 except LookupError as e:raise HTTPException(404,str(e)) from e
 except ValueError as e:raise HTTPException(409,str(e)) from e
 except IntegrityError as e:raise HTTPException(409,"Ce paiement a déjà été annulé ou corrigé") from e

@router.get('/day')
def school_day(day:str|None=Query(None),actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
 """School cash day (Desktop cash_day_summary): status, totals per currency, operations, closure snapshots."""
 if 'finance.cash.day.close' not in actor.permissions:need(actor,'finance.cash.other.read')
 with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as c:
  r=_report(c,actor,day)
 r['operations']=_names(services,r['operations']);return r
@router.post('/day/close')
def close_school_day(idempotency_key:str|None=_HeaderE(None,alias='Idempotency-Key'),actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
 """G-CAI-3/4 — global closure of the school's cash day (Desktop close_cash_day), individual sessions kept.
 Owner 2026-12-06: a closure PREPARED offline is replayed by the outbox with its Idempotency-Key and the moment it was
 really made (X-EduSync-Made-At, same rule as the cash sessions): a closure decided yesterday evening and sent this morning
 closes YESTERDAY, once."""
 need(actor,'finance.cash.day.close')
 try:
  with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as c:
   repo=PostgresCashIntegrityRepository(c);target=None
   from edusync.shared.infrastructure.replay import is_replay,made_at
   if is_replay() and made_at() is not None:
    target=c.execute(text("SELECT CAST(CAST(:t AS timestamptz) AS date)"),{'t':made_at()}).scalar_one()
    if target>repo.today():target=None
   def run():
    r,changed=repo.close_day(actor.school_id,user_id=actor.user_id,day=target)
    if changed:
     _audit(c,actor,'CLOSE_CASH_DAY','CashDay',actor.school_id,None,{'day':r['day'],'totals':r['totals'],'sessions':r['sessions']})
     from edusync.modules.alerts.application.school_alerts import cash_day_closed
     cash_day_closed(c,services=services,school_id=actor.school_id,report=r,actor_user_id=actor.user_id)
    return {k:v for k,v in r.items() if k!='operations'}
   key=(idempotency_key or '').strip()
   if not key:return run()
   if len(key)>180:raise HTTPException(400,'Idempotency-Key trop longue')
   return IdempotentExecutor(PostgresIdempotencyRepository(c)).execute(scope_key=str(actor.school_id),idempotency_key=key,operation='FINANCE_CLOSE_CASH_DAY',
     payload={'day':str(target) if target else None},school_id=str(actor.school_id),actor_user_id=str(actor.user_id),action=lambda:(200,_plain_json(run()))).body
 except (IdempotencyConflict,IdempotencyInProgress) as e:raise HTTPException(409,str(e)) from e
 except ValueError as e:raise HTTPException(409,str(e)) from e
def _plain_json(v):
 """Nested report (totals list, dates, Decimals) made JSON-safe for the idempotency store."""
 import json
 return json.loads(json.dumps(v,default=str))
class ReopenBody(BaseModel):reason:str=Field(min_length=5,max_length=500)
@router.post('/day/reopen')
def reopen_school_day(b:ReopenBody,actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
 """G-CAI-2 — Desktop reopen_cash_day: today's closed day, explicit reason, audited."""
 need(actor,'finance.cash.reopen')
 try:
  with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as c:
   r=PostgresCashIntegrityRepository(c).reopen_day(actor.school_id,user_id=actor.user_id,reason=b.reason)
   _audit(c,actor,'REOPEN_CASH_DAY','CashDay',actor.school_id,{'closed':True},{'closed':False,'day':r['day']},reason=b.reason)
   return {k:v for k,v in r.items() if k!='operations'}
 except ValueError as e:raise HTTPException(409,str(e)) from e

@router.get('/day/journal.pdf')
def day_journal_pdf(day:str|None=Query(None),actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
 """G-DOC-3 — Desktop export_cash_journal_pdf for the school's day."""
 need(actor,'finance.cash.journal.export');need(actor,'finance.cash.other.read')
 with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as c:
  r=_report(c,actor,day);name=_school_name(c,actor.school_id);school=load_school_identity(c,actor.school_id)
 r['operations']=_names(services,r['operations']);data=cash_journal_pdf(school_name=name,report=r,school=school)
 archive_generated_tx(services,actor,data=data,fmt='PDF',required_capability='finance.cash.journal.export',document_code='finance.cash.journal',title=f"Journal de caisse du {r['day']}",file_name=f"journal_caisse_{r['day']}.pdf")
 return _Stream(_BytesIO(data),media_type='application/pdf',headers={'Content-Disposition':f'inline; filename="journal_caisse_{r["day"]}.pdf"'})
@router.get('/day/report-preview')
def day_report_preview(day: str | None = Query(None), actor: ActorContext = Depends(require_school_actor),
                       services: AppServices = Depends(get_services)):
    need(actor, 'finance.reports.daily.generate')
    with services.tenant_db.tenant_transaction(school_id=actor.school_id, user_id=actor.user_id) as conn:
        report = _report(conn, actor, day)
    fields = ('payment_id', 'party', 'class_label', 'allocation_detail', 'amount', 'currency', 'reference', 'reversed')
    payments = [{key: operation.get(key) for key in fields} for operation in report['operations']
                if operation['source'] == 'PAIEMENT_ELEVE' and operation.get('payment_id')]
    return {**{key: report[key] for key in ('day', 'status', 'totals')}, 'payments': payments}


@router.get('/day/report.pdf')
def day_report_pdf(day:str|None=Query(None),preview:bool=Query(False),actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
 """G-DOC-3 — Daily financial report. Preview is transient; an official generation is archived."""
 need(actor,'finance.reports.daily.generate')
 with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as c:
  r=_report(c,actor,day);name=_school_name(c,actor.school_id);school=load_school_identity(c,actor.school_id)
  me=c.execute(text("SELECT full_name FROM users WHERE id=:u"),{'u':str(actor.user_id)}).scalar()
 r['operations']=_names(services,r['operations'])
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
        _, items = sessions.page(a, z, status=status, membership_id=membership_id, limit=200, offset=0); name = _school_name(c, actor.school_id)
        data = _sessions_xlsx(school_name=name, start=a.isoformat(), end=z.isoformat(), sessions=items)
    archive_generated_tx(services, actor, data=data, fmt='XLSX', required_capability='finance.cash.journal.export', document_code='finance.cash.sessions',
                         title=f"Historique des caisses du {a} au {z}", file_name=f"caisses_{a}_{z}.xlsx")
    return _Stream(_BytesIO(data), media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet', headers={'Content-Disposition': f'attachment; filename="caisses_{a}_{z}.xlsx"'})


@router.get('/{session_id}/journal.pdf')
def session_journal_pdf(session_id: UUID, actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services)):
    need(actor, 'finance.cash.read'); need(actor, 'finance.cash.journal.export')
    with _refusals(), _sessions(services, actor) as (c, sessions):
        (session, ops), name = sessions.export(session_id), _school_name(c, actor.school_id)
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
        (session, ops), name = sessions.export(session_id), _school_name(c, actor.school_id)
    day = str(session['business_date'])
    data = _session_xlsx(school_name=name, session=session, cashier=session['cashier_name'], operations=ops)
    archive_generated_tx(services, actor, data=data, fmt='XLSX', required_capability='finance.cash.journal.export', document_code='finance.cash.session_journal',
                         title=f"Journal de caisse de {session['cashier_name']} du {day}", file_name=f"journal_caisse_{day}.xlsx")
    return _Stream(_BytesIO(data), media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet', headers={'Content-Disposition': f'attachment; filename="journal_caisse_{day}.xlsx"'})
