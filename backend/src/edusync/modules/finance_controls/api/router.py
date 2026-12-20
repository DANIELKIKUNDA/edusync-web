from contextlib import contextmanager
from decimal import Decimal
from datetime import date
from uuid import UUID
from fastapi import APIRouter,Depends,HTTPException,Query
from pydantic import BaseModel,Field
from typing import Literal
from sqlalchemy.exc import IntegrityError
from edusync.adapters.postgres_checkout_tender import PostgresAuditTrail
from edusync.adapters.postgres_decision_desk import PostgresDecisionRegisters,PostgresDecisions,PostgresGroupTargets,PostgresResponsibilities
from edusync.adapters.postgres_financial_decisions import PostgresFinancialDecisionsRepository
from edusync.adapters.postgres_payment_arrangements import PostgresDeferrals,PostgresHistoryLines,PostgresPaymentPlans,PostgresPupilScope
from edusync.modules.finance_controls.application.cancel_history_line import CancelHistoryLineHandler
from edusync.modules.finance_controls.application.decisions import CancelDecisionHandler,RecalculateHandler,RecordDecisionHandler
from edusync.modules.finance_controls.application.deferrals import DeferCharge,DeferChargeHandler,DeferralQueries,EndDeferralHandler
from edusync.modules.finance_controls.application.group_decision import DecideForGroup,DecideForGroupHandler
from edusync.modules.finance_controls.application.payment_plans import EndPaymentPlanHandler,PaymentPlanQueries,SetPaymentPlan,SetPaymentPlanHandler
from edusync.modules.finance_controls.application.responsibilities import PlanSettlement,PlanSettlementHandler,SetPayer,SetPayerHandler
from edusync.modules.finance_controls.domain.arrangements import NotFound,OutOfScope
from edusync.modules.finance_controls.domain.decisions import DecisionRule,Invalid
from edusync.bootstrap.dependencies import require_school_actor,get_services
from edusync.bootstrap.services import AppServices
from edusync.shared.application.context import ActorContext
router=APIRouter(tags=['Centre financier · Décisions financières'])
def need(a,c):
 try:a.require(c)
 except PermissionError as e:raise HTTPException(403,str(e))
# Owner, 2026-11-17: « l'interface ne doit jamais afficher une classe qui n'est pas de son périmètre » — a section-scoped
# actor (préfet, directeur de section, des études, de discipline) sees only the pupils of his classes, unless the role is
# given « toute l'école » in Accès & rôles.
def scope(c,actor,cap):return PostgresPupilScope(c,actor,cap).classes()
def guard_student(c,actor,cap,student_id=None,charge_id=None):
 allowed=PostgresPupilScope(c,actor,cap)
 with _refusals():
  if student_id:allowed.require_pupil(student_id)
  else:allowed.require_charge(charge_id)
@contextmanager
def _refusals():
 try:yield
 except NotFound as e:raise HTTPException(404,str(e)) from e
 except OutOfScope as e:raise HTTPException(403,str(e)) from e
 except Invalid as e:raise HTTPException(422,str(e)) from e
 except ValueError as e:raise HTTPException(409,str(e)) from e
def _tx(services,actor):return services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id)

@router.get('/decisions')
def decisions(status:str='ACTIVE',actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
 need(actor,'finance.decisions.read')
 with _tx(services,actor) as c:
  return {'items':PostgresDecisionRegisters(c,actor).decisions(status,**scope(c,actor,'finance.decisions.read'))}
import json as _json
def _plain(v):return _json.loads(_json.dumps(v,default=str))
from fastapi import Header as _IdemHeader
from edusync.adapters.postgres_idempotency import PostgresIdempotencyRepository as _IdemRepo
from edusync.shared.application.idempotency import IdempotencyConflict as _IdemConflict, IdempotencyInProgress as _IdemBusy, IdempotentExecutor as _IdemExec
def _once(c,actor,key,operation,payload,run,status=200):
 """Owner 2026-12-06 (décisions financières hors connexion): a decision or a report recorded on a phone without network is
 replayed with its Idempotency-Key — a replay after a lost answer returns the first result, never a second decision."""
 key=(key or '').strip()
 if len(key)>180:raise HTTPException(400,'Idempotency-Key trop longue')
 if not key:return run()
 try:return _IdemExec(_IdemRepo(c)).execute(scope_key=str(actor.school_id),idempotency_key=key,operation=operation,payload=payload,
   school_id=str(actor.school_id),actor_user_id=str(actor.user_id),action=lambda:(status,_plain(run()))).body
 except (_IdemConflict,_IdemBusy) as e:raise HTTPException(409,str(e)) from e
class DecisionBody(BaseModel):
 """Desktop create_financial_decision (N3-C). decision_type = nature; the former Web field names are kept."""
 enrollment_id:UUID;decision_type:str;scope_type:str='ALL_FEES';scope_ref:str|None=Field(default=None,max_length=80);charge_id:UUID|None=None
 value_type:str|None=None;amount:Decimal=Field(default=Decimal('0'),ge=0,max_digits=18,decimal_places=2);currency:str=Field(default='CDF',pattern='^(CDF|USD)$')
 priority:int=Field(default=100,ge=0,le=10000);cumulative:bool=True;period_start:date|None=None;period_end:date|None=None
 effective_date:date|None=None;effective_to:date|None=None;reason:str=Field(min_length=3,max_length=500);reference:str|None=Field(default=None,max_length=120)
def _deciding(c,actor,cap):return actor.school_id,PostgresDecisions(c,actor),PostgresPupilScope(c,actor,cap)
@router.post('/decisions')
def create_decision(b:DecisionBody,idempotency_key:str|None=_IdemHeader(None,alias='Idempotency-Key'),actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
 need(actor,'finance.decisions.create')
 scope_type,target=(('CHARGE',str(b.charge_id)) if b.charge_id and b.scope_type in ('ALL_FEES','CHARGE') else (b.scope_type,b.scope_ref))
 with _refusals(),_tx(services,actor) as c:
  def run():
   rule=DecisionRule.of(kind=b.decision_type,scope_type=scope_type,target=target,value_type=b.value_type or ('FIXED' if b.charge_id else 'PERCENT'),value=b.amount,currency=b.currency,
    reason=b.reason,reference=b.reference,priority=b.priority,cumulative=b.cumulative,period_start=b.period_start,period_end=b.period_end,effective_from=b.effective_date,effective_to=b.effective_to)
   return RecordDecisionHandler(*_deciding(c,actor,'finance.decisions.create'),PostgresAuditTrail(c,actor))(b.enrollment_id,rule)
  return _once(c,actor,idempotency_key,'FINANCE_CREATE_DECISION',b.model_dump(mode='json'),run)
class CancelBody(BaseModel):reason:str=Field(min_length=3,max_length=500)
@router.post('/decisions/{decision_id}/cancel')
def cancel_decision(decision_id:UUID,b:CancelBody,idempotency_key:str|None=_IdemHeader(None,alias='Idempotency-Key'),actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
 need(actor,'finance.decisions.cancel')
 with _refusals(),_tx(services,actor) as c:
  handler=CancelDecisionHandler(*_deciding(c,actor,'finance.decisions.cancel'),PostgresAuditTrail(c,actor))
  return _once(c,actor,idempotency_key,'FINANCE_CANCEL_DECISION',{**b.model_dump(mode='json'),'id':str(decision_id)},lambda:handler(decision_id,b.reason))
@router.post('/enrollments/{enrollment_id}/recalculate')
def recalculate(enrollment_id:UUID,actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
 need(actor,'finance.decisions.create')
 with _refusals(),_tx(services,actor) as c:
  return {'applications':RecalculateHandler(*_deciding(c,actor,'finance.decisions.create'))(enrollment_id)}
@router.get('/charges/{charge_id}/explanation')
def charge_explanation(charge_id:UUID,actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
 """G-DEC-3 — Desktop charge_financial_explanation: gross, benefit, decisions applied in order, net, settled, remaining."""
 need(actor,'finance.decisions.read')
 try:
  with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as c:
   guard_student(c,actor,'finance.decisions.read',charge_id=charge_id)
   return _plain(PostgresFinancialDecisionsRepository(c).explanation(actor.school_id,charge_id))
 except LookupError as e:raise HTTPException(404,str(e)) from e
@router.get('/students/{student_id}/view')
def operator_view(student_id:UUID,year_id:UUID|None=None,actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
 """G-DEC-4 — Desktop student_financial_operator_view (read only, never infers cash)."""
 need(actor,'finance.decisions.read')
 try:
  with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as c:
   guard_student(c,actor,'finance.decisions.read',student_id=student_id)
   return _plain(PostgresFinancialDecisionsRepository(c).operator_view(actor.school_id,student_id,year_id))
 except LookupError as e:raise HTTPException(404,str(e)) from e
@router.get('/follow-up')
def follow_up(year_id:UUID|None=None,actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
 """G-DEC-4 — Desktop financial_operator_follow_up (decisions with their applications, planned responsibilities)."""
 need(actor,'finance.decisions.read')
 with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as c:
  return _plain(PostgresFinancialDecisionsRepository(c).follow_up(actor.school_id,year_id,scope(c,actor,'finance.decisions.read')))
class ChargeResponsibilityBody(BaseModel):
 responsibility_type:str=Field(pattern='^(FAMILY_CASH|PAYROLL_DEDUCTION|THIRD_PARTY)$');planned_amount:Decimal=Field(gt=0,max_digits=18,decimal_places=2)
 responsible_name:str|None=Field(default=None,max_length=160);reference:str|None=Field(default=None,max_length=120);reason:str=Field(min_length=3,max_length=500)
@router.post('/charges/{charge_id}/responsibility')
def set_charge_responsibility(charge_id:UUID,b:ChargeResponsibilityBody,actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
 need(actor,'finance.responsibility.set')
 with _refusals(),_tx(services,actor) as c:
  handler=PlanSettlementHandler(PostgresResponsibilities(c,actor),PostgresPupilScope(c,actor,'finance.responsibility.set'),PostgresAuditTrail(c,actor))
  return _plain(handler(PlanSettlement(charge_id,b.responsibility_type,b.planned_amount,b.responsible_name,b.reference,b.reason)))

@router.get('/responsibilities')
def responsibilities(actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
 need(actor,'finance.responsibility.read')
 with _tx(services,actor) as c:
  return {'items':PostgresDecisionRegisters(c,actor).responsibilities(**scope(c,actor,'finance.responsibility.read'))}
class ResponsibilityBody(BaseModel):
 enrollment_id:UUID;responsibility_mode:str;responsible_label:str|None=Field(default=None,max_length=160);effective_from:date;effective_until:date|None=None;notes:str|None=Field(default=None,max_length=500)
@router.post('/responsibilities')
def set_responsibility(b:ResponsibilityBody,actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
 need(actor,'finance.responsibility.set')
 with _refusals(),_tx(services,actor) as c:
  return SetPayerHandler(PostgresResponsibilities(c,actor),PostgresPupilScope(c,actor,'finance.responsibility.set'))(
   SetPayer(b.enrollment_id,b.responsibility_mode,b.responsible_label,b.effective_from,b.effective_until,b.notes))

@router.get('/credits')
def credits(status:str=Query('OPEN',pattern='^(OPEN|CONSUMED|REFUNDED|CANCELLED|ALL)$'),actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
 need(actor,'finance.credits.read')
 with _tx(services,actor) as c:
  return {'items':PostgresDecisionRegisters(c,actor).credits(status,**scope(c,actor,'finance.credits.read')),'read_only':True}

# Décision groupée (20/11/2026).
class GroupDecisionBody(BaseModel):
 group:Literal['STAFF_CHILDREN']='STAFF_CHILDREN';decision_type:str='EXEMPTION';fee_codes:list[str]=Field(min_length=1,max_length=30)
 value_type:Literal['PERCENT','FIXED']='PERCENT';amount:Decimal=Field(default=Decimal('100'),ge=0,max_digits=18,decimal_places=2)
 currency:str=Field(default='CDF',pattern='^(CDF|USD)$');effective_date:date|None=None;reason:str=Field(min_length=3,max_length=500);execute:bool=False
@router.post('/decisions/group')
def group_decision(b:GroupDecisionBody,actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
 need(actor,'finance.decisions.create')
 with _refusals(),_tx(services,actor) as c:
  handler=DecideForGroupHandler(actor.school_id,PostgresGroupTargets(c,actor,scope(c,actor,'finance.decisions.create')),PostgresDecisions(c,actor),PostgresAuditTrail(c,actor))
  return handler(DecideForGroup(b.group,b.decision_type,tuple(b.fee_codes),b.value_type,b.amount,b.currency,b.effective_date,b.reason,b.execute))

# Report d'un frais d'inscription (29/11/2026).
class DeferralBody(BaseModel):
 charge_id:UUID;until_date:date;reason:str=Field(min_length=3,max_length=700)
class DeferralEndBody(BaseModel):reason:str=Field(min_length=3,max_length=700)
@router.get('/enrollments/{enrollment_id}/deferrals')
def list_deferrals(enrollment_id:UUID,actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
 need(actor,'finance.decisions.read')
 with _refusals(),_tx(services,actor) as c:
  return _plain(DeferralQueries(PostgresDeferrals(c,actor),PostgresPupilScope(c,actor,'finance.decisions.read')).of_enrollment(enrollment_id))
@router.post('/enrollments/{enrollment_id}/deferrals')
def create_deferral(enrollment_id:UUID,b:DeferralBody,idempotency_key:str|None=_IdemHeader(None,alias='Idempotency-Key'),actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
 need(actor,'finance.decisions.create')
 with _refusals(),_tx(services,actor) as c:
  handler=DeferChargeHandler(PostgresDeferrals(c,actor),PostgresPupilScope(c,actor,'finance.decisions.create'),PostgresAuditTrail(c,actor),date.today())
  return _once(c,actor,idempotency_key,'FINANCE_CREATE_DEFERRAL',{**b.model_dump(mode='json'),'enrollment_id':str(enrollment_id)},
    lambda:handler(DeferCharge(enrollment_id,b.charge_id,b.until_date,b.reason)))
@router.post('/deferrals/{deferral_id}/end')
def end_deferral(deferral_id:UUID,b:DeferralEndBody,idempotency_key:str|None=_IdemHeader(None,alias='Idempotency-Key'),actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
 need(actor,'finance.decisions.cancel')
 with _refusals(),_tx(services,actor) as c:
  handler=EndDeferralHandler(PostgresDeferrals(c,actor),PostgresPupilScope(c,actor,'finance.decisions.cancel'),PostgresAuditTrail(c,actor))
  return _once(c,actor,idempotency_key,'FINANCE_END_DEFERRAL',{**b.model_dump(mode='json'),'id':str(deferral_id)},lambda:handler(deferral_id,b.reason))
@router.get('/students/{student_id}/deferrals')
def student_deferrals(student_id:UUID,actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
 need(actor,'finance.decisions.read')
 with _refusals(),_tx(services,actor) as c:
  return _plain(DeferralQueries(PostgresDeferrals(c,actor),PostgresPupilScope(c,actor,'finance.decisions.read')).of_student(student_id))

# Plan de paiement d'un élève (07/12/2026).
class RhythmBody(BaseModel):
 amount:Decimal=Field(gt=0,max_digits=14,decimal_places=2);currency:str=Field(pattern='^(CDF|USD)$')
 until_month:str|None=Field(default=None,pattern=r'^\d{4}-(0[1-9]|1[0-2])$');reason:str=Field(min_length=3,max_length=700)
 start_month:str|None=Field(default=None,pattern=r'^\d{4}-(0[1-9]|1[0-2])$')
@router.get('/students/{student_id}/payment-rhythm')
def student_rhythm(student_id:UUID,actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
 need(actor,'finance.decisions.read')
 with _refusals(),_tx(services,actor) as c:
  allowed=PostgresPupilScope(c,actor,'finance.decisions.read');return PaymentPlanQueries(PostgresPaymentPlans(c,actor,allowed)).of_student(student_id,allowed)
@router.post('/students/{student_id}/payment-rhythm')
def set_rhythm(student_id:UUID,b:RhythmBody,idempotency_key:str|None=_IdemHeader(None,alias='Idempotency-Key'),actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
 need(actor,'finance.decisions.create')
 with _refusals(),_tx(services,actor) as c:
  allowed=PostgresPupilScope(c,actor,'finance.decisions.create');handler=SetPaymentPlanHandler(PostgresPaymentPlans(c,actor,allowed),allowed,PostgresAuditTrail(c,actor),date.today())
  return _once(c,actor,idempotency_key,'FINANCE_SET_PAYMENT_RHYTHM',{**b.model_dump(mode='json'),'student_id':str(student_id)},
    lambda:handler(SetPaymentPlan(student_id,b.amount,b.currency,b.start_month,b.until_month,b.reason)))
@router.post('/payment-rhythms/{rhythm_id}/end')
def end_rhythm(rhythm_id:UUID,b:DeferralEndBody,idempotency_key:str|None=_IdemHeader(None,alias='Idempotency-Key'),actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
 need(actor,'finance.decisions.cancel')
 with _refusals(),_tx(services,actor) as c:
  allowed=PostgresPupilScope(c,actor,'finance.decisions.cancel');handler=EndPaymentPlanHandler(PostgresPaymentPlans(c,actor,allowed),allowed,PostgresAuditTrail(c,actor))
  return _once(c,actor,idempotency_key,'FINANCE_END_PAYMENT_RHYTHM',{**b.model_dump(mode='json'),'id':str(rhythm_id)},lambda:handler(rhythm_id,b.reason))
@router.get('/payment-rhythm-suggestions')
def rhythm_suggestions(actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
 need(actor,'finance.decisions.read')
 with _tx(services,actor) as c:
  return {'items':PaymentPlanQueries(PostgresPaymentPlans(c,actor,PostgresPupilScope(c,actor,'finance.decisions.read'))).suggestions()}

# Annuler une ligne de reprise (01/12/2026). Même autorité que la contre-opération d'un encaissement d'une caisse clôturée.
class HistoryCancelBody(BaseModel):reason:str=Field(min_length=3,max_length=500)
@router.post('/history-lines/{ledger_id}/cancel')
def cancel_history_line(ledger_id:UUID,b:HistoryCancelBody,actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
 need(actor,'finance.payments.reverse.supervisor')
 try:
  with _refusals(),_tx(services,actor) as c:
   return CancelHistoryLineHandler(PostgresHistoryLines(c,actor),PostgresPupilScope(c,actor,'finance.payments.reverse.supervisor'),PostgresAuditTrail(c,actor))(ledger_id,b.reason)
 except IntegrityError as e:raise HTTPException(409,'Cette ligne de reprise est déjà annulée') from e
