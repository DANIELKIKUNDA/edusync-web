from contextlib import contextmanager
from datetime import date
from types import SimpleNamespace
from uuid import UUID
import pytest
from fastapi import HTTPException
from edusync.adapters import postgres_report_desk as desk
from edusync.modules.finance_reports.api import router as reports
from edusync.shared.infrastructure.object_storage import ObjectStorageError
from edusync.shared.application.context import ActorContext
SID=UUID('00000000-0000-0000-0000-000000000001'); UID=UUID('00000000-0000-0000-0000-000000000002'); MID=UUID('00000000-0000-0000-0000-000000000003'); PID=UUID('00000000-0000-0000-0000-000000000004')
class Result:
 def __init__(self,row=None):self.row=row
 def mappings(self):return self
 def first(self):return self.row
class DB:
 def __init__(self,conn):self.conn=conn;self.committed=False;self.rolled_back=False
 @contextmanager
 def tenant_transaction(self,**_):
  try:yield self.conn;self.committed=True
  except Exception:self.rolled_back=True;raise
def actor():return ActorContext(school_id=SID,user_id=UID,membership_id=MID,permissions=frozenset(['finance.receipts.read','finance.receipts.print','finance.reports.periodic.generate']),capability_scopes=(('finance.reports.periodic.generate','SCHOOL',None),))

def report_body():return reports.PeriodicPdfBody(profile_code='CONSOLIDE',period_type='JOURNALIER',start=date(2026,10,25),end=date(2026,10,25))
def test_official_archive_failure_rolls_back_number(monkeypatch):
 class Conn:
  def execute(self,sql,params):return Result(None)
 class Repo:
  def __init__(self,conn):pass
  def report_rows(self,*_,**__):return {'profile':{'title':'RAPPORT FINANCIER'},'totals':{},'partial_reporting_mode':'SEPARATE'}
  def cash_ledger(self,*_,**__):return {}
  def register(self,*_,**__):return {'id':str(PID),'label':'RAP-001'}
 monkeypatch.setattr(reports,'PostgresPeriodicReportsRepository',Repo)
 monkeypatch.setattr(reports,'load_school_identity',lambda *_:{'name':'École'})
 monkeypatch.setattr(reports,'periodic_report_pdf',lambda **_:b'%PDF-report')
 monkeypatch.setattr(desk,'archive_official_pdf_strict',lambda *_a,**_k:(_ for _ in ()).throw(ObjectStorageError('unavailable')))
 db=DB(Conn())
 with pytest.raises(HTTPException) as exc:reports.periodic_pdf(report_body(),idempotency_key='report-2026-10-25-unique-001',actor=actor(),services=SimpleNamespace(tenant_db=db))
 assert exc.value.status_code==503 and db.rolled_back and not db.committed

def test_retry_returns_same_archived_bytes(monkeypatch):
 class Conn:
  def execute(self,sql,params):
   if 'FROM finance_generated_reports r LEFT JOIN generated_documents' in str(sql):return Result({'report_label':'RAP-001','profile_code':'CONSOLIDE','period_type':'JOURNALIER','start_date':date(2026,10,25),'end_date':date(2026,10,25),'generated_by':UID,'document_generation_id':PID,'object_key':f'schools/{SID}/documents/report.pdf'})
   return Result()
 monkeypatch.setattr(desk,'read_official_pdf',lambda *_:b'%PDF-original')
 monkeypatch.setattr(reports,'PostgresPeriodicReportsRepository',lambda *_:None)   # any read or new number would fail on None
 db=DB(Conn());response=reports.periodic_pdf(report_body(),idempotency_key='report-2026-10-25-unique-001',actor=actor(),services=SimpleNamespace(tenant_db=db))
 assert response.body==b'%PDF-original' and response.headers['x-report-number']=='RAP-001' and response.headers['x-report-replayed']=='yes' and db.committed

def test_school_specific_profiles_are_not_global_defaults():
    result=reports.report_profiles(actor=actor())
    codes={p['code'] for p in result['profiles']}
    assert 'CONSOLIDE' in codes
    assert 'INSCRIPTION_JUIN' not in codes and 'JOURNAL_ECUSSON' not in codes
