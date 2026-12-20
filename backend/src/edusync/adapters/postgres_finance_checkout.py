from __future__ import annotations
from decimal import Decimal
from uuid import UUID
from sqlalchemy import text
from edusync.modules.finance_checkout.domain.models import DueCharge

class PostgresFinanceCheckoutRepository:
 def __init__(self,conn):self.conn=conn
 def _cash_payable(self,school_id:UUID,rows)->list[DueCharge]:
  """Amount still payable at the cash desk, same definition as finance_charge_effective + recovery:
  net - active charge decisions (exemptions...) - outside-cash regularizations (historical import), minus paid."""
  ids=[str(r['id']) for r in rows]
  adj={}
  if ids:
   adj={str(a['id']):a for a in self.conn.execute(text("""SELECT c.id,
     finance_charge_decision_amount(c.id) decisions,
     coalesce((SELECT sum(r.amount) FROM finance_charge_regularizations r WHERE r.school_id=c.school_id AND r.charge_id=c.id),0) outside_cash
     FROM finance_charges c WHERE c.school_id=:sid AND c.id=ANY(CAST(:ids AS uuid[]))"""),{'sid':str(school_id),'ids':ids}).mappings().all()}
  out=[]
  for r in rows:
   a=adj.get(str(r['id']),{}); payable_net=max(Decimal('0'),Decimal(str(r['net_amount']))-Decimal(str(a.get('decisions',0)))-Decimal(str(a.get('outside_cash',0))))
   out.append(DueCharge(UUID(str(r['id'])),r['label'],r['currency'],payable_net,Decimal(str(r['paid_amount'])),r['periodicity'],r['period_label'],r['period_order'],r.get('sequence_group'),r.get('sequence_order')))
  return out
 def charges(self,school_id:UUID,enrollment_id:UUID):
  """Facade of application/account_queries.py, for the callers that still hold this repository."""
  from edusync.adapters.postgres_pupil_accounts import pupil_accounts
  return pupil_accounts(self,school_id).balance(UUID(str(enrollment_id)))
 def anticipation(self,school_id:UUID,enrollment_id:UUID,currency:str):
  # A plan is offered by the school; a parent does not need prior enrollment.
  # Membership is only the remembered decision for this child.
  row=self.conn.execute(text("""SELECT p.id plan_id,p.label,p.rules_json,coalesce(m.status,'AVAILABLE') membership_status
   FROM enrollments e JOIN finance_anticipation_plans p ON p.school_id=e.school_id AND p.academic_year_id=e.academic_year_id AND p.enabled=true AND p.currency=:cur
   LEFT JOIN finance_anticipation_memberships m ON m.school_id=p.school_id AND m.plan_id=p.id AND m.enrollment_id=e.id
   WHERE e.school_id=:sid AND e.id=:eid AND e.status='VALIDATED'
   ORDER BY CASE coalesce(m.status,'AVAILABLE') WHEN 'ACCEPTED' THEN 0 WHEN 'AVAILABLE' THEN 1 ELSE 2 END,p.updated_at DESC LIMIT 1"""),{'sid':str(school_id),'eid':str(enrollment_id),'cur':currency}).mappings().first()
  if not row:return None
  d=dict(row);d['accepted']=d['membership_status']=='ACCEPTED';d['available']=True;return d
 def _lock_idempotency_key(self,school_id:UUID,idempotency_key:str):
  # Serialises concurrent requests carrying the same key: the second one waits, then sees the committed payment.
  self.conn.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:k,0))"),{'k':f'finance-payment:{school_id}:{idempotency_key}'})
 def _require_day_open(self,school_id,session_id):
  # N3-B / G-CAI-4: no collection on a school cash day closed globally (Desktop: "La caisse du jour est clôturée").
  from edusync.adapters.postgres_cash_integrity import PostgresCashIntegrityRepository
  day=self.conn.execute(text("SELECT business_date FROM finance_cash_sessions WHERE id=:id"),{'id':str(session_id)}).scalar_one()
  ci=PostgresCashIntegrityRepository(self.conn);ci.require_day_open(school_id,day)
  ci.require_session_of_today(day)          # 2026-11-27: never into the forgotten session of a past day
 def collect(self,school_id:UUID,user_id:UUID,membership_id:UUID,enrollment_id:UUID,charge_ids:list[UUID],amount:Decimal,currency:str,idempotency_key:str,use_anticipation:bool=False,mode:str='CASH',reference:str|None=None):
  """Facade of the command application/collect_payment.py, for the callers that still hold this repository."""
  from edusync.modules.finance_checkout.application.collect_payment import CollectPayment
  from edusync.modules.finance_checkout.domain.payment import Payment
  payment=Payment(UUID(str(enrollment_id)),tuple(charge_ids),Decimal(str(amount)),currency,mode,reference)
  return self._collect_payment(school_id,user_id,membership_id)(CollectPayment(payment,idempotency_key,use_anticipation))
 def _collect_payment(self,school_id:UUID,user_id:UUID,membership_id:UUID):
  from edusync.adapters.postgres_payment_ledger import PostgresPaymentLedger
  from edusync.modules.finance_checkout.application.collect_payment import CollectPaymentHandler
  return CollectPaymentHandler(PostgresPaymentLedger(self,school_id,user_id,membership_id))

 def family_collect(self,school_id:UUID,user_id:UUID,membership_id:UUID,family_id:UUID,lines:list[dict],idempotency_key:str,mode:str='CASH',reference:str|None=None):
  """Facade of the command application/collect_family_basket.py (cash desk and admission)."""
  from edusync.adapters.postgres_family_basket import PostgresFamilyBasketLedger
  from edusync.modules.finance_checkout.application.collect_family_basket import CollectFamilyBasket,CollectFamilyBasketHandler
  from edusync.modules.finance_checkout.domain.family_basket import FamilyBasket
  from edusync.modules.finance_checkout.domain.payment import Payment
  collect=self._collect_payment(school_id,user_id,membership_id)
  basket=FamilyBasket(UUID(str(family_id)),tuple(Payment(UUID(str(l['enrollment_id'])),tuple(UUID(str(c)) for c in l['charge_ids']),Decimal(str(l['amount'])),l['currency'],mode,reference) for l in lines),mode,reference)
  return CollectFamilyBasketHandler(PostgresFamilyBasketLedger(collect.ledger),collect)(CollectFamilyBasket(basket,idempotency_key))

 def print_settings(self,school_id:UUID)->dict:
  from edusync.adapters.postgres_print_settings import PostgresPrintSettings
  return PostgresPrintSettings(self.conn,school_id).read()
 def next_receipt_number(self,school_id:UUID)->str:
  # Desktop next_receipt_no (parity lot L7): PREFIX-YEAR-000123, one atomic counter per calendar year, consumed inside the
  # payment transaction (a rollback gives the number back).
  from datetime import date
  year=date.today().year
  n=self.conn.execute(text('''INSERT INTO finance_receipt_sequences(school_id,year,last_number) VALUES(:sid,:y,1)
   ON CONFLICT(school_id,year) DO UPDATE SET last_number=finance_receipt_sequences.last_number+1 RETURNING last_number'''),{'sid':str(school_id),'y':year}).scalar_one()
  prefix=(self.print_settings(school_id).get('receipt_prefix') or 'REC').strip().upper()
  return f"{prefix}-{year}-{int(n):06d}"
