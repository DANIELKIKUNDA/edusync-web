"""Write side of migration_import (lifted from the routes, architecture of 20/12/2026)."""
from __future__ import annotations

from edusync.adapters.postgres_migration_import import PostgresMigrationImportDesk
from datetime import date
from uuid import UUID, uuid4
from decimal import Decimal
from edusync.modules.audit.domain.audit import AuditRecord
from edusync.adapters.postgres_repositories import PostgresAuditRepository, PostgresOutboxRepository
from edusync.modules.sync.domain.outbox import OutboxMessage
from edusync.modules.schooling.domain.models import Family, Guardian, Student, Enrollment, generate_family_label, ContactStatus
from edusync.adapters.postgres_schooling import PostgresSchoolingRepository
from edusync.modules.personnel.domain.models import StaffMember, StaffCategory, StaffStatus
from edusync.adapters.postgres_personnel import PostgresPersonnelRepository
from edusync.shared.application.errors import NotFound, Refused


STALE_ANALYSIS="Les données ont changé depuis l'analyse de ce lot : analysez de nouveau le fichier"

def clean(v): return ' '.join(str(v or '').strip().split())

def norm(v): return clean(v).casefold()

def _batch_rows(conn,kind,sid,limit,offset):
 if kind=='students':
  total=PostgresMigrationImportDesk(conn).count_student_import_batches({'sid':sid});rows=PostgresMigrationImportDesk(conn).select_student_import_batches_3({'sid':sid,'lim':limit,'off':offset})
 elif kind=='staff':
  total=PostgresMigrationImportDesk(conn).count_staff_import_batches({'sid':sid});rows=PostgresMigrationImportDesk(conn).select_staff_import_batches_2({'sid':sid,'lim':limit,'off':offset})
 else:
  total=PostgresMigrationImportDesk(conn).count_financial_history_import_batches({'sid':sid});rows=PostgresMigrationImportDesk(conn).select_financial_history_import_batches_2({'sid':sid,'lim':limit,'off':offset})
 return total,rows

def _batch_control_rows(conn,kind,sid,bid):
 if kind=='students':
  b=PostgresMigrationImportDesk(conn).select_student_import_batches_4({'sid':sid,'bid':bid});r=PostgresMigrationImportDesk(conn).select_student_import_rows_2({'sid':sid,'bid':bid})
 elif kind=='staff':
  b=PostgresMigrationImportDesk(conn).select_staff_import_batches_3({'sid':sid,'bid':bid});r=PostgresMigrationImportDesk(conn).select_staff_import_rows_2({'sid':sid,'bid':bid})
 else:
  b=PostgresMigrationImportDesk(conn).select_financial_history_import_batches_3({'sid':sid,'bid':bid});r=PostgresMigrationImportDesk(conn).select_financial_history_import_rows_3({'sid':sid,'bid':bid})
 return b,r

def _cancel_batch(conn,kind,sid,bid):
 if kind=='students':
  b=PostgresMigrationImportDesk(conn).select_student_import_batches_5({'sid':sid,'bid':bid})
 elif kind=='staff':
  b=PostgresMigrationImportDesk(conn).select_staff_import_batches_4({'sid':sid,'bid':bid})
 elif kind=='finance-history':
  b=PostgresMigrationImportDesk(conn).select_financial_history_import_batches_4({'sid':sid,'bid':bid})
 else: raise NotFound('Type d’import inconnu')
 if not b: raise NotFound('Lot d’import introuvable')
 if b['status']=='EXECUTED': raise Refused('Un lot exécuté ne peut pas être annulé', 409)
 if b['status']!='CANCELLED': PostgresMigrationImportDesk(conn).cancel_batch({'sid':sid,'bid':bid}, kind=kind)
 return b


def execute(conn, *, actor, batch_id, body, idempotency_key):
    b=PostgresMigrationImportDesk(conn).select_student_import_batches_2({'sid':actor.school_id,'b':batch_id})
    if not b:raise NotFound('Lot introuvable')
    if b['status']=='EXECUTED':return {'batch_id':str(batch_id),'status':'EXECUTED','imported':b['valid_rows']+b['warning_rows'],'replayed':True}
    if b['error_rows']:raise Refused("Corrigez les lignes en erreur puis analysez de nouveau le fichier", 409)
    if b['warning_rows'] and not body.accept_warnings:raise Refused('Des avertissements existent ; confirmation explicite requise', 409)
    rows=PostgresMigrationImportDesk(conn).select_student_import_rows({'sid':actor.school_id,'b':batch_id}); repo=PostgresSchoolingRepository(conn); imported=[]
    for r in rows:
     n=dict(r['normalized_payload'])
     # Re-validate at execution: another batch may have imported the same pupils since this one was analyzed.
     now_dup=PostgresMigrationImportDesk(conn).select_students_2({'sid':actor.school_id,'a':norm(n.get('last_name')),'b':norm(n.get('middle_name')),'c':norm(n.get('first_name'))})
     if now_dup and r['status']!='WARNING':raise Refused(STALE_ANALYSIS, 409)
     fid=uuid4(); label,origin=generate_family_label(guardian_name=n.get('guardian_name'),student_name=' '.join(filter(None,[n.get('last_name'),n.get('middle_name'),n.get('first_name')]))); family=Family(school_id=actor.school_id,id=fid,code=f"IMP-{uuid4().hex[:10].upper()}",display_name=label,display_name_origin=origin,phone=n.get('guardian_phone'),email=n.get('guardian_email'),address=n.get('address'),contact_status=ContactStatus.COMPLETE if n.get('guardian_phone') else ContactStatus.TO_COMPLETE,notes='Créé par import EduSync');repo.create_family(family)
     if n.get('guardian_name'):
      g=Guardian(school_id=actor.school_id,full_name=n['guardian_name'],phone=n.get('guardian_phone'),email=n.get('guardian_email'));repo.create_guardian(g);repo.link_guardian(actor.school_id,family_id=fid,guardian_id=g.id,role='TUTEUR',is_primary=True)
     sid=uuid4(); mat=f"IMP-{date.today().year}-{uuid4().hex[:8].upper()}"; st=Student(school_id=actor.school_id,id=sid,family_id=fid,matricule=mat,last_name=n['last_name'],middle_name=n['middle_name'],first_name=n['first_name'],gender=n['gender'],birth_date=date.fromisoformat(n['birth_date']) if n.get('birth_date') else None,birth_place=n.get('birth_place'),nationality=n.get('nationality'),address=n.get('address'),previous_school=n.get('previous_school'),notes=n.get('notes'));repo.create_student(st)
     en=Enrollment(school_id=actor.school_id,student_id=sid,academic_year_id=b['academic_year_id'],class_id=UUID(n['class_id']),enrollment_kind=n.get('enrollment_kind') or ('TRANSFER_IN' if n.get('previous_school') else 'NEW'),origin_school=None if n.get('enrollment_kind')=='REENROLLMENT' else n.get('previous_school'),notes='Import EduSync',**({'enrolled_on':date.fromisoformat(n['enrolled_on'])} if n.get('enrolled_on') else {}));repo.create_enrollment(en)
     PostgresMigrationImportDesk(conn).update_student_import_rows({'s':sid,'e':en.id,'id':r['id']});imported.append(str(sid))
    PostgresMigrationImportDesk(conn).update_student_import_batches_2({'b':batch_id})
    PostgresAuditRepository(conn).append(AuditRecord(action='STUDENT_IMPORT_EXECUTED',entity_type='student_import_batch',entity_id=batch_id,actor_user_id=actor.user_id,membership_id=actor.membership_id,school_id=actor.school_id,source=actor.source,new_data={'imported':len(imported),'accept_warnings':body.accept_warnings,'separate_households_confirmed':True},correlation_id=actor.correlation_id,idempotency_key=idempotency_key))
    PostgresOutboxRepository(conn).add(OutboxMessage(event_type='STUDENT_IMPORT_EXECUTED',aggregate_type='student_import_batch',aggregate_id=batch_id,school_id=actor.school_id,payload={'imported':len(imported)},correlation_id=actor.correlation_id,deduplication_key=f'import:{batch_id}'))
    return {'batch_id':str(batch_id),'status':'EXECUTED','imported':len(imported),'student_ids':imported[:50]}


def execute_staff(conn, *, actor, batch_id, body):
    b=PostgresMigrationImportDesk(conn).select_staff_import_batches({'sid':actor.school_id,'b':batch_id})
    if not b:raise NotFound('Lot introuvable')
    if b['status']=='EXECUTED':return {'batch_id':str(batch_id),'status':'EXECUTED','imported':b['valid_rows']+b['warning_rows'],'replayed':True}
    if b['error_rows']>0:raise Refused('Le lot contient des erreurs', 409)
    if b['warning_rows']>0 and not body.accept_warnings:raise Refused('Confirmation explicite requise pour les avertissements', 409)
    rows=PostgresMigrationImportDesk(conn).select_staff_import_rows({'sid':actor.school_id,'b':batch_id});repo=PostgresPersonnelRepository(conn);done=0
    for row in rows:
     n=dict(row['normalized_payload'])
     if PostgresMigrationImportDesk(conn).select_staff_members_3({'sid':actor.school_id,'no':n['employee_no']}):raise Refused(STALE_ANALYSIS, 409)
     member=StaffMember(school_id=actor.school_id,employee_no=n['employee_no'],last_name=n['last_name'],first_name=n.get('first_name'),middle_name=n.get('middle_name'),gender=n.get('gender'),birth_date=date.fromisoformat(n['birth_date']) if n.get('birth_date') else None,phone=n.get('phone'),email=n.get('email'),address=n.get('address'),category=StaffCategory(n['category']),qualification=n.get('qualification'),specialty=n.get('specialty'),hire_date=date.fromisoformat(n['hire_date']) if n.get('hire_date') else None,status=StaffStatus(n['status']),notes=n.get('notes'));repo.create_staff(member);done+=1
     PostgresMigrationImportDesk(conn).update_staff_import_rows({'staff':member.id,'id':row['id']})
    PostgresMigrationImportDesk(conn).update_staff_import_batches_2({'b':batch_id})
    PostgresAuditRepository(conn).append(AuditRecord(action='STAFF_IMPORT_EXECUTED',entity_type='staff_import_batch',entity_id=batch_id,actor_user_id=actor.user_id,membership_id=actor.membership_id,school_id=actor.school_id,source=actor.source,new_data={'imported':done},correlation_id=actor.correlation_id))
    PostgresOutboxRepository(conn).add(OutboxMessage(school_id=actor.school_id,aggregate_type='staff_import_batch',aggregate_id=batch_id,event_type='STAFF_IMPORT_EXECUTED',payload={'batch_id':str(batch_id),'imported':done}))
    return {'batch_id':str(batch_id),'status':'EXECUTED','imported':done,'replayed':False}


def execute_finance_history(conn, *, actor, batch_id, body):
    b=PostgresMigrationImportDesk(conn).select_financial_history_import_batches({'sid':actor.school_id,'b':batch_id})
    if not b:raise NotFound('Lot introuvable')
    if b['status']=='EXECUTED':return {'batch_id':str(batch_id),'status':'EXECUTED','imported':b['valid_rows']+b['warning_rows'],'replayed':True,'cash_created':False}
    if b['error_rows']>0:raise Refused('Le lot contient des erreurs', 409)
    if b['warning_rows']>0 and not body.accept_warnings:raise Refused('Confirmation explicite requise pour les avertissements', 409)
    rows=PostgresMigrationImportDesk(conn).select_financial_history_import_rows_2({'sid':actor.school_id,'b':batch_id});done=0
    expanded=[]
    for row in rows:
     n=dict(row['normalized_payload'])
     for a in (n.get('allocations') or [{'charge_id':n['charge_id'],'amount':n['amount']}]):expanded.append((row,{**n,'charge_id':a['charge_id'],'amount':a['amount'],'_row_amount':n['amount']}))
    ledgered=set()
    for row,n in expanded:
     # Lock the obligation and recompute what is still owed now (cash payments, decisions and
     # regularizations may have happened since analysis, including earlier rows of this batch).
     ch=PostgresMigrationImportDesk(conn).select_finance_charge_regularizations_3({'sid':actor.school_id,'ch':n['charge_id']})
     if not ch:raise Refused(STALE_ANALYSIS, 409)
     still_due=Decimal(str(ch['net_amount']))-Decimal(str(ch['decisions']))-Decimal(str(ch['paid_amount']))-Decimal(str(ch['outside_cash']))
     if Decimal(str(n['amount']))>still_due:raise Refused(STALE_ANALYSIS+' (montant supérieur au reste dû)', 409)
     if n.get('reference') and row.get('status')!='WARNING' and PostgresMigrationImportDesk(conn).select_financial_history_import_ledger({'sid':actor.school_id,'r':n['reference'],'a':n['amount'],'c':n['currency']}):raise Refused(STALE_ANALYSIS+' (référence déjà reprise)', 409)
     rid=uuid4();reason='Reprise historique importée — hors caisse'+(f" · {n['notes']}" if n.get('notes') else '')
     PostgresMigrationImportDesk(conn).insert_finance_charge_regularizations({'id':rid,'sid':actor.school_id,'ch':n['charge_id'],'a':n['amount'],'reason':reason[:240],'ref':n.get('reference'),'u':actor.user_id,'dt':n['paid_on']})
     if row['id'] not in ledgered:   # one ledger line per source row (a spread row posts several regularizations)
      ledgered.add(row['id'])
      PostgresMigrationImportDesk(conn).insert_financial_history_import_ledger({'sid':actor.school_id,'b':batch_id,'row':row['id'],'ch':n['charge_id'],'r':rid,'d':n['paid_on'],'ref':n.get('reference'),'a':n.get('_row_amount',n['amount']),'c':n['currency']})
     PostgresMigrationImportDesk(conn).update_financial_history_import_rows({'r':rid,'id':row['id']});done+=1
    PostgresMigrationImportDesk(conn).update_financial_history_import_batches_2({'b':batch_id})
    PostgresAuditRepository(conn).append(AuditRecord(action='FINANCIAL_HISTORY_IMPORT_EXECUTED',entity_type='financial_history_import_batch',entity_id=batch_id,actor_user_id=actor.user_id,membership_id=actor.membership_id,school_id=actor.school_id,source=actor.source,new_data={'imported':len(ledgered),'cash_created':False,'receipt_created':False},correlation_id=actor.correlation_id));PostgresOutboxRepository(conn).add(OutboxMessage(school_id=actor.school_id,aggregate_type='financial_history_import_batch',aggregate_id=batch_id,event_type='FINANCIAL_HISTORY_IMPORT_EXECUTED',payload={'batch_id':str(batch_id),'imported':len(ledgered),'cash_created':False}))
    return {'batch_id':str(batch_id),'status':'EXECUTED','imported':len(ledgered),'replayed':False,'cash_created':False,'receipt_created':False}


def cancel_import_batch(conn, *, actor, batch_id, kind, reason):
    _cancel_batch(conn,kind,actor.school_id,batch_id)
    PostgresAuditRepository(conn).append(AuditRecord(action='IMPORT_BATCH_CANCELLED',entity_type='import_batch',entity_id=batch_id,actor_user_id=actor.user_id,membership_id=actor.membership_id,school_id=actor.school_id,source=actor.source,new_data={'kind':kind,'reason':reason},correlation_id=actor.correlation_id))
