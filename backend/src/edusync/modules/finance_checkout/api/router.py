from decimal import Decimal
from uuid import UUID
from fastapi import APIRouter,Depends,Header,HTTPException,Query
from pydantic import BaseModel,Field
from sqlalchemy.exc import IntegrityError
from sqlalchemy import text
from edusync.bootstrap.dependencies import require_school_actor,get_services
from edusync.bootstrap.services import AppServices
from edusync.shared.application.context import ActorContext
from edusync.adapters.postgres_finance_checkout import PostgresFinanceCheckoutRepository
router=APIRouter(tags=['Centre financier · Encaissement'])
def need(a,c):
 try:a.require(c)
 except PermissionError as e:raise HTTPException(403,str(e))
# Owner, 2026-11-17: a section-scoped actor (préfet, directeur…) never sees the finances of a pupil outside his classes.
from edusync.adapters.class_scope import pupil_in_scope as _pupil_in_scope, visible_class_ids as _visible_class_ids
def need_pupil(services,actor,cap,*,enrollment_id=None,student_id=None):
 with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as conn:
  if not _pupil_in_scope(conn,actor,(cap,),enrollment_id=enrollment_id,student_id=student_id):raise HTTPException(403,'Cet élève est hors de votre périmètre')
def need_plan_view(a):
 # Desktop applicable_anticipation_plans / anticipation_payment_preview carry no role check: whoever records the parent's
 # decision or collects with a plan at the cash desk sees the applicable plans (no extra right to grant the cashier).
 if not any(c in a.permissions for c in ('finance.anticipation.collect','finance.anticipation_membership.set')):need(a,'finance.anticipation_plans.read')
@router.get('/search')
def search(q:str=Query(...,min_length=1),actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
 need(actor,'finance.checkout.search')
 with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as conn:return {'items':PostgresFinanceCheckoutRepository(conn).search(actor.school_id,q)}
@router.get('/offline-pack')
def offline_pack(actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
 """Cash desk without network (owner decision 2026-10-25): pupils of the active year + payable charges, read-only.
 Payments recorded offline are sent later with their Idempotency-Key; the server re-checks everything at that time."""
 need(actor,'finance.checkout.offline_cash');need(actor,'finance.checkout.search');need(actor,'finance.checkout.balance.read')
 from datetime import datetime,timezone
 with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as conn:
  people,balances=PostgresFinanceCheckoutRepository(conn).offline_pack(actor.school_id)
  # family payment plans (07/12/2026): the cash desk without network still proposes the plan amount
  rhythms={str(r['enrollment_id']):{'id':str(r['id']),'amount':str(r['amount']),'currency':r['currency'],'until_month':r['until_month'],'reason':r['reason']}
           for r in conn.execute(text("SELECT id,enrollment_id,amount,currency,to_char(until_month,'YYYY-MM') until_month,reason FROM finance_payment_rhythms WHERE school_id=:s AND ended_at IS NULL"),{'s':str(actor.school_id)}).mappings()}
 return _jsonable_any({'generated_at':datetime.now(timezone.utc).isoformat(),'people':people,'balances':balances,'rhythms':rhythms})
@router.get('/family/{family_id}/children')
def children(family_id:UUID,actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
 need(actor,'finance.checkout.search')
 with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as conn:return {'items':PostgresFinanceCheckoutRepository(conn).family_children(actor.school_id,family_id)}
@router.get('/balance/{enrollment_id}')
def balance(enrollment_id:UUID,actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
 need(actor,'finance.checkout.balance.read');need_pupil(services,actor,'finance.checkout.balance.read',enrollment_id=enrollment_id)
 with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as conn:
  # 'rhythm': the family's payment plan decided by the direction (owner 2026-12-07) — the cash desk prefills its amount.
  from edusync.modules.finance_controls.api.router import open_rhythm
  return {'items':PostgresFinanceCheckoutRepository(conn).charges(actor.school_id,enrollment_id),'rhythm':open_rhythm(conn,actor.school_id,enrollment_id)}
def _audit(conn,actor,action,entity_type,entity_id,new):
 import json as _json
 from sqlalchemy import text as _t
 conn.execute(_t("""INSERT INTO audit_events(school_id,actor_user_id,membership_id,action,entity_type,entity_id,source,new_json)
  VALUES(:sid,:uid,:mid,:a,:et,:eid,'WEB',CAST(:n AS jsonb))"""),{'sid':str(actor.school_id),'uid':str(actor.user_id),'mid':str(actor.membership_id),
  'a':action,'et':entity_type,'eid':str(entity_id),'n':_json.dumps(new,default=str)})

@router.get('/anticipation-plans/{enrollment_id}')
def anticipation_plans_for(enrollment_id:UUID,actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
 # Desktop applicable_anticipation_plans: active, effective plans whose scope matches the student's class, with membership.
 need_plan_view(actor)
 from edusync.adapters.postgres_anticipation import PostgresAnticipationRepository
 try:
  with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as conn:
   return {'items':_jsonable_any(PostgresAnticipationRepository(conn).applicable_plans(actor.school_id,enrollment_id))}
 except ValueError as e:raise HTTPException(409,str(e)) from e
class MembershipBody(BaseModel):
 enrollment_id:UUID;status:str=Field(pattern='^(ENROLLED|DECLINED|PAUSED)$');notes:str|None=Field(default=None,max_length=500)
@router.post('/anticipation-plans/{plan_id}/membership')
def anticipation_membership(plan_id:UUID,body:MembershipBody,actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
 # Desktop set_anticipation_membership: the parent joins, declines or pauses (installments rebuilt, target frozen).
 need(actor,'finance.anticipation_membership.set')
 from edusync.adapters.postgres_anticipation import PostgresAnticipationRepository
 try:
  with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as conn:
   out,old=PostgresAnticipationRepository(conn).set_membership(actor.school_id,body.enrollment_id,plan_id,status=body.status,user_id=actor.user_id,notes=body.notes)
   _audit(conn,actor,'ANTICIPATION_MEMBERSHIP_SET','AnticipationMembership',out['id'],{'plan_id':str(plan_id),'enrollment_id':str(body.enrollment_id),
          'status':out['status'],'snapshot_target_amount':str(out['snapshot_target_amount']),'previous':(old or {}).get('status')})
   return _jsonable_any(out)
 except LookupError as e:raise HTTPException(404,str(e)) from e
 except ValueError as e:raise HTTPException(409,str(e)) from e
@router.get('/anticipation-plans/{plan_id}/preview')
def anticipation_preview(plan_id:UUID,enrollment_id:UUID,month:str=Query(...,pattern='^(0[1-9]|1[0-2])$'),actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
 need_plan_view(actor)
 from edusync.adapters.postgres_anticipation import PostgresAnticipationRepository
 try:
  with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as conn:
   return _jsonable_any(PostgresAnticipationRepository(conn).preview(actor.school_id,enrollment_id,plan_id,month))
 except LookupError as e:raise HTTPException(404,str(e)) from e
 except ValueError as e:raise HTTPException(409,str(e)) from e
class PlanCollectBody(BaseModel):
 enrollment_id:UUID;plan_id:UUID;contribution_month:str=Field(pattern='^(0[1-9]|1[0-2])$');amount:Decimal=Field(gt=0);currency:str=Field(pattern='^(CDF|USD)$')
 mode:str='CASH';reference:str|None=Field(default=None,max_length=80)
@router.post('/collect-plan')
def collect_plan(body:PlanCollectBody,idempotency_key:str|None=Header(None,alias='Idempotency-Key'),actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
 # Desktop record_monthly_payment_with_anticipation: current month first, then only the plan's target months.
 need(actor,'finance.anticipation.collect')
 if not idempotency_key:raise HTTPException(400,'Idempotency-Key obligatoire')
 from edusync.adapters.postgres_anticipation import PostgresAnticipationRepository
 try:
  with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as conn:
   out=PostgresAnticipationRepository(conn).collect_with_plan(actor.school_id,user_id=actor.user_id,membership_id=actor.membership_id,enrollment_id=body.enrollment_id,
        plan_id=body.plan_id,contribution_month=body.contribution_month,amount=body.amount,currency=body.currency,idempotency_key=idempotency_key,mode=body.mode,reference=body.reference)
   if not out.get('replayed'):_audit(conn,actor,'ANTICIPATION_PAYMENT_RECORDED','FinancePayment',out['id'],{'plan_id':str(body.plan_id),'contribution_month':body.contribution_month,'amount':out['amount'],'allocations':out['allocations']})
   return out
 except LookupError as e:raise HTTPException(404,str(e)) from e
 except ValueError as e:raise HTTPException(409,str(e)) from e
 except IntegrityError as e:raise HTTPException(409,'Opération refusée : elle violerait une règle financière (montant déjà réglé)') from e
def _jsonable_any(v):
 import json as _json
 return _json.loads(_json.dumps(v,default=str))

@router.get('/payment-options')
def payment_options(actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
 # The modes the school accepts (Desktop payment policy), shown at the cash desk.
 need(actor,'finance.checkout.collect')
 from edusync.adapters.postgres_settings import PostgresSettingsRepository
 with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as conn:
  p=PostgresSettingsRepository(conn).get_payment_policy(actor.school_id)
  return {'accepted_modes':p['accepted_modes'],'partial_payments_enabled':p['partial_payments_enabled'],'partial_min_amount':p['partial_min_amount'],
          'future_charge_payments_enabled':p['future_charge_payments_enabled'],'advance_payments_enabled':p['advance_payments_enabled']}
@router.get('/registration-bundle/{enrollment_id}')
def registration_bundle(enrollment_id:UUID,actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
 # Desktop registration_bundle_due (parity lot L4): obligations required at enrollment, to settle before other fees.
 need(actor,'finance.checkout.balance.read');need_pupil(services,actor,'finance.checkout.balance.read',enrollment_id=enrollment_id)
 from edusync.adapters.postgres_fee_schedules import PostgresFeeScheduleRepository
 with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as conn:return PostgresFeeScheduleRepository(conn).registration_bundle_due(actor.school_id,enrollment_id)
@router.get('/anticipation/{enrollment_id}')
def anticipation(enrollment_id:UUID,currency:str=Query(...,pattern='^(CDF|USD)$'),actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
 need(actor,'finance.anticipation_plans.read');need_pupil(services,actor,'finance.anticipation_plans.read',enrollment_id=enrollment_id)
 with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as conn:
  plan=PostgresFinanceCheckoutRepository(conn).anticipation(actor.school_id,enrollment_id,currency)
  return {'available':bool(plan and plan.get('available')),'accepted':bool(plan and plan.get('accepted')),'membership_status':plan.get('membership_status') if plan else None,'plan':plan}
class CollectBody(BaseModel):
 enrollment_id:UUID;charge_ids:list[UUID]=Field(min_length=1);amount:Decimal=Field(gt=0);currency:str;use_anticipation:bool=False
 mode:str='CASH';reference:str|None=Field(default=None,max_length=80)
@router.post('/collect')
def collect(body:CollectBody,idempotency_key:str|None=Header(None,alias='Idempotency-Key'),actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
 need(actor,'finance.checkout.collect')
 if not idempotency_key:raise HTTPException(400,'Idempotency-Key obligatoire')
 try:
  with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as conn:return PostgresFinanceCheckoutRepository(conn).collect(actor.school_id,actor.user_id,actor.membership_id,body.enrollment_id,body.charge_ids,body.amount,body.currency,idempotency_key,body.use_anticipation,mode=body.mode,reference=body.reference)
 except ValueError as e:raise HTTPException(409,str(e)) from e
 # Database invariants (e.g. received > obligation) are business conflicts, never a 500.
 except IntegrityError as e:raise HTTPException(409,'Opération refusée : elle violerait une règle financière (montant déjà réglé)') from e

class TenderWithFundBody(BaseModel):
  # The parent enters one tender. It is split into a normal payment and a separate
  # advance fund inside ONE database transaction, never into an anticipation plan.
  enrollment_id:UUID;charge_ids:list[UUID]=Field(min_length=1,max_length=24)
  amount:Decimal=Field(gt=0,max_digits=18,decimal_places=2);currency:str=Field(pattern='^(CDF|USD)$')
  mode:str='CASH';reference:str|None=Field(default=None,max_length=80)

@router.post('/collect-with-fund')
def collect_with_fund(body:TenderWithFundBody,idempotency_key:str|None=Header(None,alias='Idempotency-Key'),actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
  # One physical tender, two distinct ledger receipts; all-or-nothing and replay-safe.
  need(actor,'finance.checkout.collect');need(actor,'finance.advance_funds.receive')
  if not idempotency_key or len(idempotency_key)>160:raise HTTPException(400,'Idempotency-Key invalide')
  from edusync.adapters.postgres_advance_funds import PostgresAdvanceFundsRepository
  payment_key=f'{idempotency_key}:pay';fund_key=f'{idempotency_key}:fund'
  try:
   with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as conn:
    conn.execute(text('SELECT pg_advisory_xact_lock(hashtextextended(:k,0))'),{'k':f'tender-with-fund:{actor.school_id}:{idempotency_key}'})
    repo=PostgresFinanceCheckoutRepository(conn);funds=PostgresAdvanceFundsRepository(conn)
    prior=conn.execute(text('''SELECT p.id payment_id,p.amount payment_amount,p.enrollment_id,p.currency,p.payment_mode,p.payment_reference,
      f.amount fund_amount,f.id fund_id,f.currency fund_currency,f.enrollment_id fund_enrollment_id,f.mode fund_mode,f.reference fund_reference
      FROM finance_payments p LEFT JOIN finance_advance_funds f ON f.school_id=p.school_id AND f.idempotency_key=:fk
      WHERE p.school_id=:sid AND p.idempotency_key=:pk'''),
      {'sid':str(actor.school_id),'pk':payment_key,'fk':fund_key}).mappings().first()
    if prior:
     saved_charge_ids={str(row[0]) for row in conn.execute(text('SELECT charge_id FROM finance_payment_allocations WHERE school_id=:sid AND payment_id=:pid'),{'sid':str(actor.school_id),'pid':str(prior['payment_id'])}).all()}
     if (saved_charge_ids!={str(i) for i in body.charge_ids} or not prior['fund_id'] or str(prior['enrollment_id'])!=str(body.enrollment_id)
        or str(prior['fund_enrollment_id'])!=str(body.enrollment_id)
        or prior['currency']!=body.currency or prior['fund_currency']!=body.currency
        or prior['payment_mode']!=body.mode or prior['fund_mode']!=body.mode
        or (prior['payment_reference'] or '')!=(body.reference or '').strip()
        or (prior['fund_reference'] or '')!=(body.reference or '').strip()
        or Decimal(str(prior['payment_amount']))+Decimal(str(prior['fund_amount']))!=body.amount):
      raise ValueError('Idempotency-Key déjà utilisée pour un autre montant ou contexte')
     payment_amount=Decimal(str(prior['payment_amount']))
     fund_amount=Decimal(str(prior['fund_amount']))
    else:
     # Hold the charges while reading their payable balance, then let collect()
     # enforce every existing priority, policy, cash-session and currency rule.
     conn.execute(text("SELECT id FROM finance_charges WHERE school_id=:sid AND enrollment_id=:eid AND status='ACTIVE' FOR UPDATE"),
       {'sid':str(actor.school_id),'eid':str(body.enrollment_id)}).all()
     rows=repo.charges(actor.school_id,body.enrollment_id)
     by_id={str(row['id']):row for row in rows}
     selected=[str(i) for i in body.charge_ids]
     if len(set(selected))!=len(selected) or any(i not in by_id for i in selected):
      raise ValueError('Sélection des frais invalide ou déjà soldée')
     if any(by_id[i]['currency']!=body.currency for i in selected):
      raise ValueError('Les frais sélectionnés doivent avoir une seule devise')
     payment_amount=sum((Decimal(str(by_id[i]['remaining'])) for i in selected),Decimal('0'))
     fund_amount=body.amount-payment_amount
     if payment_amount<=0 or fund_amount<=0:
      raise ValueError('Aucun excédent : utilisez l’encaissement normal')
    payment=repo.collect(actor.school_id,actor.user_id,actor.membership_id,body.enrollment_id,
      body.charge_ids,payment_amount,body.currency,payment_key,False,mode=body.mode,reference=body.reference)
    fund=funds.receive(actor.school_id,user_id=actor.user_id,membership_id=actor.membership_id,
      enrollment_id=body.enrollment_id,amount=fund_amount,currency=body.currency,
      mode=body.mode,reference=body.reference,idempotency_key=fund_key)
    if not payment.get('replayed') and not fund.get('replayed'):
     _audit(conn,actor,'CHECKOUT_TENDER_WITH_FUND','FinancePayment',payment['id'],
       {'payment_amount':str(payment_amount),'fund_amount':str(fund_amount),
        'fund_id':str(fund['id']),'currency':body.currency})
    return _jsonable_any({'payment':payment,'fund':fund,'payment_amount':payment_amount,
      'fund_amount':fund_amount,'replayed':bool(payment.get('replayed'))})
  except ValueError as e:raise HTTPException(409,str(e)) from e
  except IntegrityError as e:raise HTTPException(409,'Opération refusée : état financier modifié, vérifiez la situation puis réessayez') from e

class BasketLine(BaseModel):
 enrollment_id:UUID;charge_ids:list[UUID]=Field(min_length=1,max_length=24);amount:Decimal=Field(gt=0,max_digits=18,decimal_places=4);currency:str=Field(pattern='^(CDF|USD)$')
class FamilyBasketBody(BaseModel):
 family_id:UUID;lines:list[BasketLine]=Field(min_length=1,max_length=20)
 mode:str='CASH';reference:str|None=Field(default=None,max_length=80)
@router.post('/family-collect')
def family_collect(body:FamilyBasketBody,idempotency_key:str|None=Header(None,alias='Idempotency-Key'),actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
 need(actor,'finance.checkout.family.collect');need(actor,'finance.checkout.collect')
 if not idempotency_key:raise HTTPException(400,'Idempotency-Key obligatoire')
 try:
  with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as conn:
   return PostgresFinanceCheckoutRepository(conn).family_collect(actor.school_id,actor.user_id,actor.membership_id,body.family_id,[l.model_dump() for l in body.lines],idempotency_key,body.mode,body.reference)
 except ValueError as e:raise HTTPException(409,str(e)) from e
 except IntegrityError as e:raise HTTPException(409,'Opération refusée : elle violerait une règle financière (montant déjà réglé)') from e
@router.get('/family-baskets/{basket_id}')
def family_basket(basket_id:UUID,actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
 need(actor,'finance.receipts.read')
 with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as conn:
  try:return PostgresFinanceCheckoutRepository(conn).family_basket(actor.school_id,basket_id)
  except Exception as e:raise HTTPException(404,'Panier introuvable') from e
@router.get('/old-debts/{student_id}')
def old_debts(student_id:UUID,actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
 need(actor,'finance.old_debt.read');need_pupil(services,actor,'finance.old_debt.read',student_id=student_id)
 with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as conn:return {'items':PostgresFinanceCheckoutRepository(conn).historical_debts(actor.school_id,student_id)}
@router.get('/products')
def products(q:str='',actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
 need(actor,'finance.products.read')
 with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as conn:return {'items':PostgresFinanceCheckoutRepository(conn).products(actor.school_id,q)}
class ProductSaleBody(BaseModel):
 student_id:UUID|None=None;enrollment_id:UUID|None=None;product_id:UUID;quantity:Decimal=Field(gt=0)
@router.post('/products/sell')
def sell_product(body:ProductSaleBody,idempotency_key:str|None=Header(None,alias='Idempotency-Key'),actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
 need(actor,'finance.products.sale')
 if not idempotency_key:raise HTTPException(400,'Idempotency-Key obligatoire')
 try:
  with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as conn:return PostgresFinanceCheckoutRepository(conn).sell_product(actor.school_id,actor.user_id,actor.membership_id,body.student_id,body.enrollment_id,body.product_id,body.quantity,idempotency_key)
 except ValueError as e:raise HTTPException(409,str(e)) from e
 # Database invariants (e.g. received > obligation) are business conflicts, never a 500.
 except IntegrityError as e:raise HTTPException(409,'Opération refusée : elle violerait une règle financière (montant déjà réglé)') from e


# --- Receipts: printing is a separate, audited action after the payment commit (Point 5B) -------------
from fastapi.responses import Response
from edusync.modules.finance_checkout.application.receipts import receipt_pdf
_PDF_HEADERS={'Cache-Control':'private, no-store','X-Content-Type-Options':'nosniff'}
def _school_for_receipt(conn,school_id):
 from sqlalchemy import text as _t
 r=conn.execute(_t("SELECT s.id,s.name,s.phone,s.email,s.address,s.city,s.province,b.logo_object_key FROM schools s LEFT JOIN school_branding b ON b.school_id=s.id WHERE s.id=:sid"),{'sid':str(school_id)}).mappings().first()
 from edusync.modules.documents.application.identity import apply_document_preferences
 return apply_document_preferences(conn,{**dict(r),'id':str(r['id'])}) if r else {'name':'École'}
def _audit_print(conn,actor,payment_id,copy_no):
 from sqlalchemy import text as _t
 conn.execute(_t("""INSERT INTO audit_events(school_id,actor_user_id,membership_id,action,entity_type,entity_id,source,new_json)
  VALUES(:sid,:uid,:mid,:a,'FinanceReceipt',:pid,'WEB',jsonb_build_object('copy_no',CAST(:n AS int)))"""),
  {'sid':str(actor.school_id),'uid':str(actor.user_id),'mid':str(actor.membership_id),'a':'FINANCE_RECEIPT_PRINTED' if copy_no==1 else 'FINANCE_RECEIPT_REPRINTED','pid':str(payment_id),'n':copy_no})
def _with_cashier(services,facts):
 """Cashier display name through the platform role (tenant role cannot read other users' rows)."""
 if facts and facts.get('school_id') and (not facts.get('cashier') or not facts.get('cashier_membership_id')):
  with services.platform_db.platform_transaction() as pc:
   member=pc.execute(text("""SELECT u.full_name,m.civility FROM users u
    LEFT JOIN school_memberships m ON m.user_id=u.id AND m.school_id=:sid
    WHERE u.id=:id"""),{'id':str(facts['actor_user_id']),'sid':str(facts['school_id'])}).mappings().first()
  if member:
   facts['cashier']=member['full_name']
   facts['cashier_civility']=member['civility']
 return facts
@router.post('/receipts/{payment_id}/print')
def print_receipt(payment_id:UUID,format:str|None=Query(None,pattern='^(A4|A5|80MM|58MM)$'),actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
 need(actor,'finance.receipts.print')
 with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as conn:
  repo=PostgresFinanceCheckoutRepository(conn);facts=repo.receipt_facts(actor.school_id,payment_id)
  if not facts:raise HTTPException(404,'Reçu introuvable')
  count=repo.receipt_copies(actor.school_id,payment_id)
  if count>=1:need(actor,'finance.receipts.reprint')
  copy=count+1  # PDF access does not prove paper output
  settings=repo.print_settings(actor.school_id)
  data=receipt_pdf(school=_school_for_receipt(conn,actor.school_id),receipts=[{**_with_cashier(services,facts),'copy_no':copy}],fmt=format or settings['receipt_format'],copies=settings.get('receipt_copies') or 1)
 return Response(data,media_type='application/pdf',headers={**_PDF_HEADERS,'Content-Disposition':f'inline; filename="recu_{facts["receipt_number"]}.pdf"'})
@router.post('/family-baskets/{basket_id}/receipts/print')
def print_basket_receipts(basket_id:UUID,format:str|None=Query(None,pattern='^(A4|A5|80MM|58MM)$'),actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
 need(actor,'documents.receipts.bundle.print');need(actor,'finance.receipts.print')
 with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as conn:
  repo=PostgresFinanceCheckoutRepository(conn)
  try:basket=repo.family_basket(actor.school_id,basket_id)
  except Exception as e:raise HTTPException(404,'Panier introuvable') from e
  receipts=[]
  for line in basket['lines']:
   pid=UUID(line['payment_id'])
   count=repo.receipt_copies(actor.school_id,pid)
   if count>=1:need(actor,'finance.receipts.reprint')
   copy=count+1  # only explicit cashier confirmation records printing
   receipts.append({**_with_cashier(services,repo.receipt_facts(actor.school_id,pid)),'copy_no':copy})
  settings=repo.print_settings(actor.school_id)
  data=receipt_pdf(school=_school_for_receipt(conn,actor.school_id),receipts=receipts,fmt=format or settings['receipt_format'],copies=settings.get('receipt_copies') or 1)
 return Response(data,media_type='application/pdf',headers={**_PDF_HEADERS,'Content-Disposition':'inline; filename="recus_panier_familial.pdf"'})
class ReceiptQueueStatusBody(BaseModel):
 status:str=Field(pattern='^(PENDING|SUBMITTED|PRINTED|FAILED)$')
 reason:str|None=Field(default=None,max_length=240)

_TODAY_START="(date_trunc('day', now() AT TIME ZONE 'Africa/Lubumbashi') AT TIME ZONE 'Africa/Lubumbashi')"

@router.post('/receipt-queue/clear-older')
def receipt_queue_clear_older(actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
 """Owner, 2026-12-01 (« la file d'attente ne diminue pas même lorsqu'on imprime ») : receipts printed through the browser
 never left « À imprimer », so the count only grew. The receipts of previous days still waiting move, in one tap, to
 « Envoyés » — never « Imprimés » (no copy is recorded; a missing ticket is still printed from « Envoyés »). Only the
 actor's own receipts, unless he sees every cash desk. Audited."""
 need(actor,'finance.receipts.print')
 own='' if 'finance.cash.other.read' in actor.permissions else ' AND p.actor_user_id=:uid'
 with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as conn:
  n=conn.execute(text("UPDATE finance_receipt_print_jobs j SET status='SUBMITTED',updated_at=now() FROM finance_payments p "
    "WHERE p.id=j.payment_id AND j.school_id=:sid AND j.status='PENDING' AND j.queued_at < "+_TODAY_START+own),
    {'sid':str(actor.school_id),'uid':str(actor.user_id)}).rowcount
  if n:
   conn.execute(text("""INSERT INTO audit_events(school_id,actor_user_id,membership_id,action,entity_type,entity_id,source,new_json)
    VALUES(:sid,:uid,:mid,'FINANCE_RECEIPT_QUEUE_CLEARED','FinanceReceiptQueue',:sid,'WEB',jsonb_build_object('moved_to_submitted',CAST(:n AS int)))"""),
    {'sid':str(actor.school_id),'uid':str(actor.user_id),'mid':str(actor.membership_id),'n':n})
  return {'moved':int(n)}

@router.get('/receipt-queue')
def receipt_queue(status:str=Query('PENDING',pattern='^(PENDING|SUBMITTED|PRINTED|FAILED|ALL)$'),limit:int=Query(50,ge=1,le=200),
                  offset:int=Query(0,ge=0),q:str=Query('',max_length=120),actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
 need(actor,'finance.receipts.read')
 own='' if 'finance.cash.other.read' in actor.permissions else ' AND p.actor_user_id=:uid'
 params={'sid':str(actor.school_id),'uid':str(actor.user_id),'status':status,'limit':limit+1,'offset':offset}
 base="FROM finance_receipt_print_jobs j JOIN finance_payments p ON p.id=j.payment_id LEFT JOIN enrollments e ON e.id=p.enrollment_id LEFT JOIN students s ON s.id=e.student_id WHERE j.school_id=:sid"+own
 search=''
 for index, term in enumerate(q.split()):
  name=f'q{index}'
  params[name]=term.lower()
  search+=f" AND strpos(lower(concat_ws(' ',p.receipt_number,s.last_name,s.middle_name,s.first_name)),:{name})>0"
 with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as conn:
  counts=conn.execute(text('SELECT j.status,count(*) total '+base+' GROUP BY j.status'),params).all()
  older=conn.execute(text("SELECT count(*) "+base+" AND j.status='PENDING' AND j.queued_at < "+_TODAY_START),params).scalar_one()
  rows=conn.execute(text("SELECT j.payment_id,j.status,j.queued_at,j.printed_at,j.failed_at,j.failure_reason,j.attempts,p.receipt_number,p.amount,p.currency,p.actor_user_id,concat_ws(' ',s.last_name,s.middle_name,s.first_name) student "+base+search+" AND (:status='ALL' OR j.status=:status) ORDER BY j.queued_at DESC,j.payment_id LIMIT :limit OFFSET :offset"),params).mappings().all()
 return {'older_pending':int(older),'counts':{key:next((int(n) for state,n in counts if state==key),0) for key in ('PENDING','SUBMITTED','PRINTED','FAILED')},'items':[_jsonable_any(dict(row)) for row in rows[:limit]],'has_more':len(rows)>limit}

@router.post('/receipt-queue/{payment_id}/status')
def receipt_queue_status(payment_id:UUID,body:ReceiptQueueStatusBody,actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
 need(actor,'finance.receipts.print')
 with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as conn:
  return _change_receipt_queue_status(conn,actor,payment_id,body)

def _change_receipt_queue_status(conn,actor,payment_id,body):
 row=conn.execute(text('SELECT j.status,p.actor_user_id FROM finance_receipt_print_jobs j JOIN finance_payments p ON p.id=j.payment_id WHERE j.school_id=:sid AND j.payment_id=:pid FOR UPDATE OF j'),{'sid':str(actor.school_id),'pid':str(payment_id)}).mappings().first()
 if not row or (str(row['actor_user_id'])!=str(actor.user_id) and 'finance.cash.other.read' not in actor.permissions):
  raise HTTPException(404,'Reçu introuvable dans la file')
 if row['status']=='PRINTED':
  if body.status in ('PRINTED','SUBMITTED'):
   return {'payment_id':str(payment_id),'status':'PRINTED'}
  raise HTTPException(409,'Reçu déjà confirmé imprimé')
 if body.status=='PRINTED':
  repo=PostgresFinanceCheckoutRepository(conn)
  if repo.receipt_copies(actor.school_id,payment_id)>=1:need(actor,'finance.receipts.reprint')
  copy=repo.record_receipt_print(actor.school_id,payment_id,actor.user_id)
  _audit_print(conn,actor,payment_id,copy)
  conn.execute(text("UPDATE finance_receipt_print_jobs SET status='PRINTED',printed_at=now(),printed_by=:uid,failed_at=NULL,failure_reason=NULL,attempts=attempts+CASE WHEN status='SUBMITTED' THEN 0 ELSE 1 END,updated_at=now() WHERE school_id=:sid AND payment_id=:pid"),{'uid':str(actor.user_id),'sid':str(actor.school_id),'pid':str(payment_id)})
 elif body.status=='SUBMITTED':
  if row['status']!='SUBMITTED':
   conn.execute(text("UPDATE finance_receipt_print_jobs SET status='SUBMITTED',failed_at=NULL,failure_reason=NULL,attempts=attempts+1,updated_at=now() WHERE school_id=:sid AND payment_id=:pid"),{'sid':str(actor.school_id),'pid':str(payment_id)})
 elif body.status=='FAILED':
  conn.execute(text("UPDATE finance_receipt_print_jobs SET status='FAILED',failed_at=now(),failure_reason=:reason,attempts=attempts+1,updated_at=now() WHERE school_id=:sid AND payment_id=:pid"),{'reason':(body.reason or 'Impression non confirmée').strip(),'sid':str(actor.school_id),'pid':str(payment_id)})
 else:
  conn.execute(text("UPDATE finance_receipt_print_jobs SET status='PENDING',failed_at=NULL,failure_reason=NULL,updated_at=now() WHERE school_id=:sid AND payment_id=:pid"),{'sid':str(actor.school_id),'pid':str(payment_id)})
 return {'payment_id':str(payment_id),'status':body.status}

class ReceiptQueueBundleBody(BaseModel):
 payment_ids:list[UUID]=Field(min_length=1,max_length=50)

class ReceiptQueueBatchStatusBody(ReceiptQueueBundleBody, ReceiptQueueStatusBody):
 pass

@router.post('/receipt-queue/status')
def receipt_queue_batch_status(body:ReceiptQueueBatchStatusBody,actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
 need(actor,'finance.receipts.print')
 if len(set(body.payment_ids))!=len(body.payment_ids):raise HTTPException(422,'Sélection de reçus invalide')
 with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as conn:
  return {'items':[_change_receipt_queue_status(conn,actor,pid,body) for pid in sorted(body.payment_ids)]}

@router.post('/receipt-queue/pdf')
def receipt_queue_pdf(body:ReceiptQueueBundleBody,format:str|None=Query(None,pattern='^(A4|A5|80MM|58MM)$'),actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
 return _receipt_queue_document(body, format, actor, services, offline_copy=False)


@router.get('/receipts/{payment_id}/offline-copy')
def receipt_offline_copy(payment_id: UUID, format: str | None = Query(None, pattern='^(A4|A5|80MM|58MM)$'),
                         actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services)):
 from base64 import b64encode
 from fastapi.responses import JSONResponse
 response = _receipt_queue_document(ReceiptQueueBundleBody(payment_ids=[payment_id]), format, actor, services, offline_copy=True)
 return JSONResponse({'pdf': b64encode(response.body).decode('ascii')}, headers=_PDF_HEADERS)


def _receipt_queue_document(body, format, actor, services, *, offline_copy):
 need(actor,'finance.receipts.print')
 if len(set(body.payment_ids))!=len(body.payment_ids):raise HTTPException(422,'Sélection de reçus invalide')
 with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as conn:
  repo=PostgresFinanceCheckoutRepository(conn);receipts=[]
  for pid in body.payment_ids:
   owner=conn.execute(text('SELECT actor_user_id FROM finance_payments WHERE school_id=:sid AND id=:pid'),{'sid':str(actor.school_id),'pid':str(pid)}).scalar_one_or_none()
   if owner is None or (str(owner)!=str(actor.user_id) and 'finance.cash.other.read' not in actor.permissions):
    raise HTTPException(404,'Reçu introuvable')
   facts=repo.receipt_facts(actor.school_id,pid)
   if not facts:raise HTTPException(404,'Reçu introuvable')
   count=repo.receipt_copies(actor.school_id,pid)
   if count>=1:need(actor,'finance.receipts.reprint')
   receipts.append({**_with_cashier(services,facts),'copy_no':count+1,'offline_copy':offline_copy})
  settings=repo.print_settings(actor.school_id)
  data=receipt_pdf(school=_school_for_receipt(conn,actor.school_id),receipts=receipts,fmt=format or settings['receipt_format'],copies=settings.get('receipt_copies') or 1)
 return Response(data,media_type='application/pdf',headers={**_PDF_HEADERS,'Content-Disposition':'inline; filename="recus_selection.pdf"'})

@router.get('/print-settings')
def get_print_settings(actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
 need(actor,'finance.receipts.read')
 with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as conn:return PostgresFinanceCheckoutRepository(conn).print_settings(actor.school_id)
class PrintSettingsBody(BaseModel):
 receipt_policy:str=Field(pattern='^(NONE|PROPOSE|AUTO_PREVIEW)$');receipt_format:str=Field(pattern='^(A4|A5|80MM|58MM)$')
 receipt_prefix:str=Field(default='REC',pattern='^[A-Za-z0-9]{1,12}$');receipt_copies:int=Field(default=1,ge=1,le=5)
 report_prefix:str=Field(default='RAP',pattern='^[A-Za-z0-9]{1,12}$')   # N3-G / G-REC-5 (Desktop document settings)
 # Settings parity pass 3: Desktop save_document_settings signatory / show_logo (None keeps the stored value).
 signatory_name:str|None=Field(default=None,max_length=120);signatory_title:str|None=Field(default=None,max_length=120);show_school_logo:bool|None=None
@router.put('/print-settings')
def put_print_settings(body:PrintSettingsBody,actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
 need(actor,'settings.documents.manage')
 from sqlalchemy import text as _t
 with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as conn:
  cur=PostgresFinanceCheckoutRepository(conn).print_settings(actor.school_id)
  sn=cur.get('signatory_name') if body.signatory_name is None else (body.signatory_name.strip() or None)
  stl=cur.get('signatory_title') if body.signatory_title is None else (body.signatory_title.strip() or None)
  logo=cur.get('show_school_logo',True) if body.show_school_logo is None else body.show_school_logo
  row=conn.execute(_t("""INSERT INTO school_print_settings(school_id,receipt_policy,receipt_format,receipt_prefix,receipt_copies,report_prefix,signatory_name,signatory_title,show_school_logo,updated_by)
   VALUES(:sid,:p,:f,:px,:cp,:rp,:sn,:st,:lg,:u)
   ON CONFLICT(school_id) DO UPDATE SET receipt_policy=EXCLUDED.receipt_policy,receipt_format=EXCLUDED.receipt_format,receipt_prefix=EXCLUDED.receipt_prefix,
   receipt_copies=EXCLUDED.receipt_copies,report_prefix=EXCLUDED.report_prefix,signatory_name=EXCLUDED.signatory_name,signatory_title=EXCLUDED.signatory_title,
   show_school_logo=EXCLUDED.show_school_logo,updated_by=EXCLUDED.updated_by,updated_at=now(),version=school_print_settings.version+1
   RETURNING receipt_policy,receipt_format,receipt_prefix,receipt_copies,report_prefix,signatory_name,signatory_title,show_school_logo,version"""),{'sid':str(actor.school_id),'p':body.receipt_policy,'f':body.receipt_format,'rp':body.report_prefix.upper(),
   'px':body.receipt_prefix.upper(),'cp':body.receipt_copies,'sn':sn,'st':stl,'lg':bool(logo),'u':str(actor.user_id)}).mappings().one()
  conn.execute(_t("""INSERT INTO audit_events(school_id,actor_user_id,membership_id,action,entity_type,entity_id,source,new_json) VALUES(:sid,:uid,:mid,'PRINT_SETTINGS_UPDATED','SchoolPrintSettings',:sid,'WEB',
   jsonb_build_object('receipt_policy',CAST(:p AS text),'receipt_format',CAST(:f AS text),'receipt_prefix',CAST(:px AS text),'receipt_copies',CAST(:cp AS integer)))"""),{'sid':str(actor.school_id),'uid':str(actor.user_id),'mid':str(actor.membership_id),'p':body.receipt_policy,'f':body.receipt_format,'px':body.receipt_prefix.upper(),'cp':body.receipt_copies})
  return dict(row)

# ---------------------------------------------------------------- N3-D — fonds anticipés (Desktop operations.py:290-470)
# Plan anticipé ≠ fonds anticipé: these routes never read nor write the payment plans.
from edusync.adapters.postgres_advance_funds import PostgresAdvanceFundsRepository
from edusync.modules.finance_cash.application.documents import advance_receipt_pdf
class AdvanceFundBody(BaseModel):
 enrollment_id:UUID;amount:Decimal=Field(gt=0,max_digits=18,decimal_places=2);currency:str=Field(pattern='^(CDF|USD)$')
 mode:str='CASH';reference:str|None=Field(default=None,max_length=120)
@router.post('/advance-funds',status_code=201)
def receive_advance_fund(b:AdvanceFundBody,idempotency_key:str|None=Header(None,alias='Idempotency-Key'),actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
 """Desktop receive_advance_fund: money received before imputation, own receipt, cashier's open session."""
 need(actor,'finance.advance_funds.receive')
 if not idempotency_key:raise HTTPException(400,'Idempotency-Key obligatoire')
 try:
  with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as conn:
   out=PostgresAdvanceFundsRepository(conn).receive(actor.school_id,user_id=actor.user_id,membership_id=actor.membership_id,enrollment_id=b.enrollment_id,amount=b.amount,currency=b.currency,mode=b.mode,reference=b.reference,idempotency_key=idempotency_key)
   if not out.get('replayed'):_audit(conn,actor,'RECEIVE_ADVANCE_FUND','AdvanceFund',out['id'],{'enrollment_id':str(b.enrollment_id),'amount':str(out['amount']),'currency':out['currency'],'receipt_number':out['receipt_number']})
   return _jsonable_any(out)
 except ValueError as e:raise HTTPException(409,str(e)) from e
@router.get('/advance-funds')
def list_advance_funds(enrollment_id:UUID|None=None,student_id:UUID|None=None,include_closed:bool=True,actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
 need(actor,'finance.advance_funds.read')
 with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as conn:
  v=_visible_class_ids(conn.connection.driver_connection,actor.school_id,actor.scopes_for('finance.advance_funds.read'))
  return {'items':_jsonable_any(PostgresAdvanceFundsRepository(conn).list(actor.school_id,enrollment_id=enrollment_id,student_id=student_id,include_closed=include_closed,class_ids=v))}
class AllocateBody(BaseModel):amount:Decimal|None=Field(default=None,gt=0,max_digits=18,decimal_places=2)
@router.post('/advance-funds/{fund_id}/allocate')
def allocate_advance_fund(fund_id:UUID,b:AllocateBody,actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
 """Desktop allocate_advance_fund: oldest payable charges of the same currency first."""
 need(actor,'finance.advance_funds.allocate')
 try:
  with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as conn:
   out=PostgresAdvanceFundsRepository(conn).allocate(actor.school_id,fund_id,user_id=actor.user_id,amount=b.amount)
   _audit(conn,actor,'ALLOCATE_ADVANCE_FUND','AdvanceFund',fund_id,{'applied':out['applied'],'available_amount':out['available_amount'],'allocations':out['allocations'],'previous_available':out.pop('old_available')})
   return out
 except LookupError as e:raise HTTPException(404,str(e)) from e
 except ValueError as e:raise HTTPException(409,str(e)) from e
 except IntegrityError as e:raise HTTPException(409,'Opération refusée : elle violerait une règle financière (montant déjà réglé)') from e
class FundCloseBody(BaseModel):reversal_type:str=Field(pattern='^(ANNULATION|REMBOURSEMENT)$');reason:str=Field(min_length=3,max_length=500)
@router.post('/advance-funds/{fund_id}/close')
def close_advance_fund(fund_id:UUID,b:FundCloseBody,actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
 """Desktop reverse_advance_fund — superior authority (GESTIONNAIRE, owner decision 2026-10-15)."""
 need(actor,'finance.advance_funds.refund')
 try:
  with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as conn:
   out=PostgresAdvanceFundsRepository(conn).close(actor.school_id,fund_id,user_id=actor.user_id,reversal_type=b.reversal_type,reason=b.reason)
   _audit(conn,actor,f'ADVANCE_FUND_{b.reversal_type}','AdvanceFund',fund_id,{'status':out['status'],'previous':out.pop('old_status'),'reason':b.reason})
   return _jsonable_any(out)
 except LookupError as e:raise HTTPException(404,str(e)) from e
 except ValueError as e:raise HTTPException(409,str(e)) from e
@router.get('/advance-funds/{fund_id}/receipt.pdf')
def advance_fund_receipt(fund_id:UUID,actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
 need(actor,'finance.advance_funds.receipt.print')
 try:
  with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as conn:
   f=PostgresAdvanceFundsRepository(conn).fund(actor.school_id,fund_id);school=_school_for_receipt(conn,actor.school_id)
 except LookupError as e:raise HTTPException(404,str(e)) from e
 if f.get('origin_type')!='PAYMENT_ADVANCE':raise HTTPException(409,'Un crédit issu d’une décision n’a pas de reçu de caisse')
 if f.get('received_by'):
  from sqlalchemy import text as _t
  with services.platform_db.platform_transaction() as pc:f['cashier']=pc.execute(_t("SELECT full_name FROM users WHERE id=:id"),{'id':str(f['received_by'])}).scalar_one_or_none()
 return Response(advance_receipt_pdf(school=school,fund=f),media_type='application/pdf',headers={'Content-Disposition':f'inline; filename="fonds_anticipe_{f.get("receipt_number")}.pdf"'})

# ---------------------------------------------------------------- N3-E — guidance (Desktop recommended_checkout, suggest_checkout_allocations, fee bundles)
from edusync.adapters.postgres_finance_checkout import CheckoutGuidance
@router.get('/recommended/{enrollment_id}')
def recommended_checkout(enrollment_id:UUID,actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
 """Admission bundle first, then the oldest charge due today; nothing future is anticipated silently."""
 need(actor,'finance.checkout.balance.read');need_pupil(services,actor,'finance.checkout.balance.read',enrollment_id=enrollment_id)
 with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as conn:
  return _jsonable_any(CheckoutGuidance(conn).recommended(actor.school_id,enrollment_id))
@router.get('/suggest/{enrollment_id}')
def suggest_allocations(enrollment_id:UUID,amount:Decimal=Query(...,gt=0),currency:str=Query(...,pattern='^(CDF|USD)$'),include_future:bool=False,actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
 need(actor,'finance.checkout.balance.read');need_pupil(services,actor,'finance.checkout.balance.read',enrollment_id=enrollment_id)
 try:
  with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as conn:
   return {'allocations':CheckoutGuidance(conn).suggest(actor.school_id,enrollment_id,amount,currency,include_future=include_future)}
 except ValueError as e:raise HTTPException(409,str(e)) from e
@router.get('/fee-bundle/{enrollment_id}')
def fee_bundle(enrollment_id:UUID,codes:str=Query('JOURNAL_CLASSE,ECUSSON',max_length=300),actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
 """Desktop fee_bundle_due (default: journal de classe + écusson); paid through the normal collect with these charges."""
 need(actor,'finance.checkout.balance.read');need_pupil(services,actor,'finance.checkout.balance.read',enrollment_id=enrollment_id)
 with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as conn:
  return _jsonable_any(CheckoutGuidance(conn).fee_bundle(actor.school_id,enrollment_id,codes.split(',')))
