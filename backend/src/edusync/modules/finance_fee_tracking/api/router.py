from contextlib import contextmanager
from uuid import UUID
from fastapi import APIRouter,Depends,HTTPException,Query
from edusync.bootstrap.dependencies import get_services,require_school_actor
from edusync.bootstrap.services import AppServices
from edusync.shared.application.context import ActorContext
from edusync.adapters.class_scope import scopes_union
from edusync.adapters.postgres_fee_tracking import PostgresFeeTrackingRepository
from edusync.modules.finance_fee_tracking.application.queries import FeeTrackingQueries
router=APIRouter(tags=['finance-fee-tracking'])
def need(a,p):
    try:a.require(p)
    except PermissionError as e:raise HTTPException(403,str(e)) from e
def need_desk_or_analysis(a):
    # Owner, 2026-11-08: the cashier receives the parents every day — the family / pupil sheet shows him the same financial
    # situation as the promoteur. He already reads each child's balance at the desk (finance.checkout.balance.read).
    if not any(c in a.permissions for c in ('finance.analysis.by_fee.read','finance.checkout.balance.read')):need(a,'finance.analysis.by_fee.read')
BY_FEE=('finance.analysis.by_fee.read',);DESK=('finance.analysis.by_fee.read','finance.checkout.balance.read')
@contextmanager
def _tracking(actor,services,caps=BY_FEE):
    with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as conn:
        yield FeeTrackingQueries(PostgresFeeTrackingRepository(conn),actor.school_id,scopes_union(actor,*caps))
@router.get('/taxonomy')
def taxonomy(year_id:UUID|None=None,class_id:UUID|None=None,section_id:UUID|None=None,currency:str='CDF',actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
    need(actor,'finance.analysis.by_fee.read')
    with _tracking(actor,services) as q:return q.taxonomy(year_id,class_id,section_id,currency)
@router.get('/overview')
def overview(year_id:UUID|None=None,currency:str='CDF',fee_type_id:UUID|None=None,category_id:str|None=None,class_id:UUID|None=None,section_id:UUID|None=None,actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
    need(actor,'finance.analysis.by_fee.read')
    with _tracking(actor,services) as q:return q.overview(year_id,currency,fee_type_id,category_id,class_id,section_id)
@router.get('/students')
def students(year_id:UUID|None=None,currency:str='CDF',fee_type_id:UUID|None=None,category_id:str|None=None,class_id:UUID|None=None,section_id:UUID|None=None,status:str|None=None,q:str|None=Query(None,max_length=80),limit:int=Query(200,ge=1,le=1000),offset:int=Query(0,ge=0),actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
    need(actor,'finance.analysis.by_fee.read')
    with _tracking(actor,services) as t:return t.students(year_id,currency,fee_type_id,category_id,class_id,section_id,status,q=q,limit=limit,offset=offset)
@router.get('/student/{student_id}')
def student(student_id:UUID,currency:str='CDF',actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
    need_desk_or_analysis(actor)
    with _tracking(actor,services,DESK) as q:return q.student(student_id,currency)
@router.get('/family/{family_id}')
def family(family_id:UUID,currency:str='CDF',actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
    need_desk_or_analysis(actor)
    with _tracking(actor,services,DESK) as q:return q.family(family_id,currency)
