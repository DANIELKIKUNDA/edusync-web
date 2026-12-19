from __future__ import annotations

from base64 import b64encode
from dataclasses import replace
from datetime import date, datetime
from io import BytesIO
from typing import Any, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from edusync.adapters.postgres_idempotency import PostgresIdempotencyRepository
from edusync.adapters.postgres_repositories import PostgresAuditRepository, PostgresOutboxRepository, PostgresSchoolRepository
from edusync.adapters.postgres_fee_schedules import PostgresFeeScheduleRepository
from edusync.adapters.postgres_schooling import PostgresSchoolingRepository
from edusync.bootstrap.dependencies import get_services, require_school_actor
from edusync.bootstrap.services import AppServices
from edusync.modules.audit.domain.audit import AuditRecord
from edusync.modules.documents.application.object_store import archive_generated
from edusync.modules.schooling.application.documents import export_schooling_pdf_bytes, export_schooling_xlsx_bytes, family_directory_pdf, family_directory_xlsx, student_directory_pdf, student_directory_xlsx, student_profile_pdf
from edusync.modules.schooling.application.use_cases import SchoolingService
from edusync.modules.schooling.domain.models import Guardian, GuardianRole
from edusync.modules.sync.domain.outbox import OutboxMessage
from edusync.shared.application.context import ActorContext
from edusync.shared.application.idempotency import IdempotentExecutor
from edusync.shared.domain.concurrency import IdempotencyConflict, IdempotencyInProgress, OptimisticConcurrencyError

router=APIRouter(tags=['Élèves, familles & inscriptions'])


def _need(actor:ActorContext, capability:str)->None:
    try: actor.require(capability)
    except PermissionError as exc: raise HTTPException(status_code=403,detail=str(exc)) from exc

def _scopes(actor:ActorContext, capability:str)->tuple[tuple[str,str|None],...]:
    scopes=actor.scopes_for(capability)
    return scopes if scopes else (() if capability in actor.permissions else ())

def _require_schoolwide_parity(actor:ActorContext, capability:str)->None:
    """Legacy parity repository methods accept school_id but not section scopes.
    Refuse section grants until these methods support scoped SQL queries.
    """
    _need(actor,capability)
    scopes=actor.scopes_for(capability)
    if not any(kind=='SCHOOL' for kind,_ in scopes):
        raise HTTPException(status_code=403,detail='Consultation non disponible pour ce périmètre de section')

def _require_whole_family_scope(repo:PostgresSchoolingRepository,school_id:UUID,
                                family_id:UUID,scopes:tuple[tuple[str,str|None],...])->None:
    """Shared-family mutations must not affect children in another section.

    A section director may read the scoped children of a shared household,
    but changing its common identity or guardians requires SCHOOL scope.
    """
    if any(kind=='SCHOOL' for kind,_ in scopes):
        return
    visible=repo._visible_ids(school_id,scopes)
    if visible is None:
        return
    all_children={row[0] for row in repo.connection.execute(
        text("SELECT id FROM students WHERE school_id=:sid AND family_id=:fid"),
        {"sid":school_id,"fid":family_id}).all()}
    if not all_children.issubset(visible):
        raise PermissionError('Foyer partagé avec une autre section : modification réservée au périmètre école')

def _key(value:str|None)->str:
    key=(value or '').strip()
    if not key: raise HTTPException(status_code=400,detail='Idempotency-Key obligatoire')
    if len(key)>180: raise HTTPException(status_code=400,detail='Idempotency-Key trop longue')
    return key

def _expected(value:str|None)->int:
    raw=(value or '').strip().replace('W/','').strip('"')
    if not raw: raise HTTPException(status_code=428,detail='If-Match obligatoire')
    try:n=int(raw)
    except ValueError as exc: raise HTTPException(status_code=400,detail='If-Match invalide') from exc
    if n<1:raise HTTPException(status_code=400,detail='Version invalide')
    return n

def _jsonable(v:Any)->Any:
    if isinstance(v,(UUID,date,datetime)):return str(v)
    if isinstance(v,dict):return {str(k):_jsonable(x) for k,x in v.items()}
    if isinstance(v,(list,tuple)):return [_jsonable(x) for x in v]
    if hasattr(v,'value'):return str(v.value)
    return v

def _error(exc:Exception):
    if isinstance(exc,PermissionError):raise HTTPException(status_code=403,detail=str(exc)) from exc
    if isinstance(exc,LookupError):raise HTTPException(status_code=404,detail=str(exc)) from exc
    if isinstance(exc,(ValueError,OptimisticConcurrencyError,IdempotencyConflict,IntegrityError)):
        raise HTTPException(status_code=409,detail=str(exc)) from exc
    if isinstance(exc,IdempotencyInProgress):raise HTTPException(status_code=409,detail=str(exc),headers={'Retry-After':'1'}) from exc
    raise exc

def _audit_outbox(conn,actor:ActorContext,*,action:str,entity_type:str,entity_id:UUID,new:dict|None,old:dict|None=None,reason:str|None=None):
    PostgresAuditRepository(conn).append(AuditRecord(action=action,entity_type=entity_type,entity_id=entity_id,actor_user_id=actor.user_id,membership_id=actor.membership_id,school_id=actor.school_id,source=actor.source,old_data=old,new_data=new,reason=reason,correlation_id=actor.correlation_id,idempotency_key=actor.idempotency_key))
    PostgresOutboxRepository(conn).add(OutboxMessage(event_type=action,aggregate_type=entity_type,aggregate_id=entity_id,school_id=actor.school_id,payload=new or {},correlation_id=actor.correlation_id,deduplication_key=f'{actor.idempotency_key or actor.correlation_id}:{action}:{entity_id}'))

def _mutate(*,services:AppServices,actor:ActorContext,key:str,operation:str,payload:dict[str,Any],action):
    request_actor=replace(actor,correlation_id=uuid4(),idempotency_key=key)
    with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as conn:
        return IdempotentExecutor(PostgresIdempotencyRepository(conn)).execute(scope_key=str(actor.school_id),idempotency_key=key,operation=operation,payload=payload,school_id=str(actor.school_id),actor_user_id=str(actor.user_id),action=lambda:action(conn,request_actor))

class GuardianInput(BaseModel):
    full_name:str=Field(min_length=2,max_length=180)
    role:GuardianRole=GuardianRole.TUTEUR
    phone:str|None=Field(default=None,max_length=48)
    email:str|None=Field(default=None,max_length=200)
    address:str|None=None
    occupation:str|None=Field(default=None,max_length=160)
    notes:str|None=None
    is_primary:bool=False

class ChildInput(BaseModel):
    student_id:UUID|None=None
    last_name:str|None=Field(default=None,max_length=120)
    middle_name:str|None=Field(default=None,max_length=120)
    first_name:str|None=Field(default=None,max_length=120)
    class_id:UUID
    gender:Literal['M','F']
    birth_date:date|None=None
    birth_place:str|None=Field(default=None,max_length=160)
    nationality:str|None=Field(default=None,max_length=96)
    address:str|None=None
    previous_school:str|None=Field(default=None,max_length=180)
    origin:Literal['NEW','REENROLLMENT','TRANSFER_IN']='NEW'
    origin_school:str|None=Field(default=None,max_length=180)
    notes:str|None=None
    enrollment_notes:str|None=None
    large_family_beneficiary:bool=False
    staff_member_id:UUID|None=None
    staff_beneficiary:bool=False
    # Direction waiver of the enrollment conditions for this child (2026-11-06), reason required; finance.decisions.create.
    condition_waiver:str|None=Field(default=None,min_length=5,max_length=300)

class AdmissionPayment(BaseModel):
    """Payment of the enrollment conditions, made in the same transaction as the enrollment (family basket)."""
    mode:Literal['CASH','MOBILE_MONEY','BANQUE','AUTRE']='CASH'
    reference:str|None=Field(default=None,max_length=80)

class FamilyEnrollmentBody(BaseModel):
    family_id:UUID|None=None
    household_query:str|None=None
    household_confidence:Literal['CERTAIN','POSSIBLE','NONE']='NONE'
    primary_guardian:GuardianInput|None=None
    additional_guardians:list[GuardianInput]=Field(default_factory=list,max_length=6)
    children:list[ChildInput]=Field(min_length=1,max_length=20)
    admission_notes:str|None=None
    payment:AdmissionPayment|None=None

class StudentPatch(BaseModel):
    last_name:str|None=Field(default=None,max_length=120)
    middle_name:str|None=Field(default=None,max_length=120)
    first_name:str|None=Field(default=None,max_length=120)
    gender:Literal['M','F']|None=None
    birth_date:date|None=None
    birth_place:str|None=Field(default=None,max_length=160)
    nationality:str|None=Field(default=None,max_length=96)
    address:str|None=None
    previous_school:str|None=Field(default=None,max_length=180)
    photo_url:str|None=None
    notes:str|None=None

class LifecycleBody(BaseModel):
    effective_date:date=Field(default_factory=date.today)
    reason:str=Field(min_length=3,max_length=700)
    destination:str|None=Field(default=None,max_length=180)

class ClassChangeBody(BaseModel):
    class_id:UUID
    effective_date:date=Field(default_factory=date.today)
    reason:str=Field(min_length=3,max_length=700)

class FamilyPatch(BaseModel):
    display_name:str|None=Field(default=None,max_length=180)
    phone:str|None=Field(default=None,max_length=48)
    email:str|None=Field(default=None,max_length=200)
    address:str|None=None
    contact_status:Literal['COMPLETE','TO_COMPLETE']|None=None
    notes:str|None=None

# ---------------------------------------------------------------- N3-H — Desktop schooling parity (before the {id} routes)
from edusync.adapters.postgres_schooling_parity import PostgresSchoolingParityRepository

@router.get('/students/probable')
def probable_students(last_name:str=Query(...,min_length=1,max_length=120),middle_name:str='',first_name:str='',birth_date:date|None=None,actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
    """G-SCO-1 — Desktop find_probable_students: likely existing pupils before a new permanent record."""
    # Search only students visible under the capability used for enrollment
    # or student consultation; a section grant never becomes a school grant.
    capability = next((cap for cap in ('students.read', 'enrollments.create', 'enrollments.reenroll')
                       if cap in actor.permissions and actor.scopes_for(cap)), None)
    if capability is None:
        raise HTTPException(status_code=403, detail='Périmètre de consultation des élèves absent')
    scopes = actor.scopes_for(capability)
    with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as conn:
        return {'items':_jsonable(PostgresSchoolingParityRepository(conn).probable_students(actor.school_id,last_name=last_name,middle_name=middle_name,first_name=first_name,birth_date=birth_date,scopes=scopes))}

@router.get('/students/{student_id}/historical-arrears')
def historical_arrears(student_id:UUID,actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
    """G-SCO-2 — Desktop student_historical_arrears: earlier years only, never mixed with the new enrollment."""
    capability = next((cap for cap in ('students.account.read', 'enrollments.create', 'enrollments.reenroll')
                       if cap in actor.permissions and actor.scopes_for(cap)), None)
    if capability is None:
        raise HTTPException(status_code=403, detail='Périmètre de consultation des arriérés absent')
    scopes = actor.scopes_for(capability)
    with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as conn:
        return {'items':_jsonable(PostgresSchoolingParityRepository(conn).historical_arrears(actor.school_id,student_id,scopes=scopes))}

@router.get('/families/diagnostics')
def family_diagnostics(actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
    """G-SCO-4 — Desktop family_contact_diagnostics (read only)."""
    _need(actor,'families.read')
    scopes=_scopes(actor,'families.read')
    with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as conn:
        return PostgresSchoolingParityRepository(conn).family_contact_diagnostics_scoped(actor.school_id,scopes=scopes)

@router.get('/families/overview')
def family_overview(year_id:UUID|None=None,actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
    _need(actor,'families.read')
    scopes=_scopes(actor,'families.read')
    with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as conn:
        return PostgresSchoolingParityRepository(conn).family_overview_scoped(actor.school_id,year_id,scopes=scopes)

@router.get('/families/kpi/{metric}')
def family_kpi(metric:str,year_id:UUID|None=None,actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
    """G-SCO-3 — Desktop family_kpi_details (LARGE_ELIGIBLE, BENEFICIARIES, STAFF_CHILDREN)."""
    _need(actor,'families.read')
    scopes=_scopes(actor,'families.read')
    try:
        with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as conn:
            return {'items':_jsonable(PostgresSchoolingParityRepository(conn).family_kpi_details_scoped(actor.school_id,metric=metric.upper(),year_id=year_id,scopes=scopes))}
    except ValueError as e:raise HTTPException(status_code=409,detail=str(e)) from e

@router.get('/summary')
def summary(actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
    _need(actor,'students.read');scopes=_scopes(actor,'students.read')
    with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as conn:return _jsonable(PostgresSchoolingRepository(conn).summary(actor.school_id,scopes=scopes))

@router.get('/students')
def students(q:str|None=None,class_id:UUID|None=None,section_id:UUID|None=None,academic_year_id:UUID|None=None,gender:Literal['M','F']|None=None,status:str|None=None,all_years:bool=False,option_id:UUID|None=None,kind:Literal['NEW','REENROLLMENT','STAFF_CHILD','MOVED','TO_COMPLETE']|None=None,limit:int=Query(100,ge=1,le=500),offset:int=Query(0,ge=0),actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
    _need(actor,'students.read');scopes=_scopes(actor,'students.read')
    with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as conn:
        rows=PostgresSchoolingRepository(conn).list_students(actor.school_id,scopes=scopes,q=q,class_id=class_id,section_id=section_id,academic_year_id=academic_year_id,gender=gender,status=status,all_years=all_years,option_id=option_id,kind=kind,limit=min(limit+1,500),offset=offset); has_more=len(rows)>limit; return {'items':_jsonable(rows[:limit]),'limit':limit,'offset':offset,'has_more':has_more}

@router.get('/students/offline-export-rows')
def offline_student_export_rows(academic_year_id: UUID | None = None, all_years: bool = False,
                                q: str | None = None, section_id: UUID | None = None, class_id: UUID | None = None,
                                option_id: UUID | None = None, gender: Literal['M','F'] | None = None,
                                status: str | None = None, kind: Literal['NEW','REENROLLMENT','STAFF_CHILD','MOVED','TO_COMPLETE'] | None = None, limit: int = Query(200, ge=1, le=1000), offset: int = Query(0, ge=0),
                                actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services)):
    _need(actor, 'students.directory.export')
    scopes = _scopes(actor, 'students.directory.export')
    with services.tenant_db.tenant_transaction(school_id=actor.school_id, user_id=actor.user_id) as conn:
        repo = PostgresSchoolingRepository(conn)
        rows = repo.list_students(actor.school_id, scopes=scopes, academic_year_id=academic_year_id,
                                  all_years=all_years, q=q, section_id=section_id, class_id=class_id,
                                  option_id=option_id, gender=gender, status=status, kind=kind, limit=limit+1, offset=offset)
        identity = _school_identity(conn, actor.school_id); school_name = identity.get('name')
    fields = ('id', 'matricule', 'last_name', 'middle_name', 'first_name', 'gender', 'status',
              'family_name', 'family_phone', 'primary_responsible', 'primary_responsible_phone',
              'birth_date', 'birth_place', 'academic_year_label', 'section_label', 'class_label',
              'class_id', 'section_id', 'class_option_id', 'enrollment_kind', 'staff_child', 'profile_completeness')
    return {'items': _jsonable([{field: row.get(field) for field in fields} for row in rows[:limit]]),
            'limit': limit, 'offset': offset, 'has_more': len(rows)>limit, 'school_name': school_name, 'school': _printed_identity(identity)}


@router.get('/students/offline-details')
def offline_student_details(limit: int = Query(25, ge=1, le=50), offset: int = Query(0, ge=0),
                            actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services)):
    _need(actor, 'students.read')
    scopes = _scopes(actor, 'students.read')
    with services.tenant_db.tenant_transaction(school_id=actor.school_id, user_id=actor.user_id) as conn:
        repo = PostgresSchoolingRepository(conn)
        students = repo.list_students(actor.school_id, scopes=scopes, all_years=True, limit=limit + 1, offset=offset)
        profiles = [repo.get_student(actor.school_id, student['id'], scopes=scopes) for student in students[:limit]]
    return {'items': _jsonable([profile for profile in profiles if profile]), 'limit': limit,
            'offset': offset, 'has_more': len(students) > limit}


@router.get('/students/offline-copy')
def offline_student_documents(limit: int = Query(10, ge=1, le=20), offset: int = Query(0, ge=0),
                              actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services)):
    _need(actor, 'students.profile.print_pdf')
    scopes = _scopes(actor, 'students.profile.print_pdf')
    with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as conn:
        repo = PostgresSchoolingRepository(conn)
        rows = repo.list_students(actor.school_id, scopes=scopes, all_years=True, limit=limit+1, offset=offset)
        school = _school_identity(conn, actor.school_id)
        copies = []
        for row in rows[:limit]:
            student = repo.get_student(actor.school_id, row['id'], scopes=scopes)
            if student:
                document = student_profile_pdf(school=school, student=student)
                copies.append({'id': str(row['id']), 'data': b64encode(document).decode('ascii')})
    return {'items': copies, 'offset': offset, 'limit': limit, 'has_more': len(rows)>limit}


@router.get('/students/{student_id}')
def student_profile(student_id:UUID,actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
    _need(actor,'students.read');scopes=_scopes(actor,'students.read')
    with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as conn:
        item=PostgresSchoolingRepository(conn).get_student(actor.school_id,student_id,scopes=scopes)
        if not item:raise HTTPException(status_code=404,detail='Élève introuvable dans votre périmètre')
        return _jsonable(item)

@router.get('/families')
def families(q:str|None=None,contact_status:str|None=None,large_family_only:bool=False,academic_year_id:UUID|None=None,enrolled_only:bool=False,limit:int=Query(100,ge=1,le=500),offset:int=Query(0,ge=0),actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
    _need(actor,'families.read');scopes=_scopes(actor,'families.read')
    with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as conn:
        rows=PostgresSchoolingRepository(conn).list_families(actor.school_id,scopes=scopes,q=q,contact_status=contact_status,large_family_only=large_family_only,academic_year_id=academic_year_id,enrolled_only=enrolled_only,limit=min(limit+1,500),offset=offset); has_more=len(rows)>limit; return {'items':_jsonable(rows[:limit]),'limit':limit,'offset':offset,'has_more':has_more}

@router.get('/families/resolve/candidates')
def resolve_households(q:str=Query(min_length=1,max_length=180),actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
    _need(actor,'families.resolve');scopes=_scopes(actor,'families.resolve')
    with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as conn:return _jsonable(PostgresSchoolingRepository(conn).resolve_households(actor.school_id,q,scopes=scopes))

# ------------------------------------------------------------- regrouper les frères et sœurs (owner, 2026-11-21)
class FamilyMergeBody(BaseModel):
    target_family_id:UUID
    source_family_ids:list[UUID]=Field(min_length=1,max_length=12)
    reason:str=Field(min_length=3,max_length=500)

def _need_whole_school(actor:ActorContext,capability:str)->None:
    """Siblings are often in several sections (primaire + secondaire): merging is reserved to a whole-school scope."""
    _need(actor,capability)
    if not any(kind=='SCHOOL' for kind,_ in _scopes(actor,capability)):
        raise HTTPException(status_code=403,detail='Regrouper des familles est réservé à un périmètre « toute l’école »')

@router.get('/families/merge/suggestions')
def family_merge_suggestions(actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
    """Probable siblings: families with the same responsible AND the same phone. Proposal only, nothing is written."""
    _need_whole_school(actor,'families.update')
    with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as conn:
        groups=PostgresSchoolingRepository(conn).family_merge_suggestions(actor.school_id)
    return _jsonable({'groups':groups,'families':sum(len(g['families']) for g in groups),'children':sum(g['children'] for g in groups)})

@router.post('/families/merge')
def merge_families(body:FamilyMergeBody,idempotency_key:str|None=Header(None,alias='Idempotency-Key'),actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
    """Children and guardians of the other families join the main family; the others are kept, marked « regroupée »
    (history), and no longer listed. Reason required, audited. No amount is changed."""
    _need_whole_school(actor,'families.update');key=_key(idempotency_key)
    try:
        def action(conn,request_actor):
            repo=PostgresSchoolingRepository(conn)
            out=repo.merge_families(actor.school_id,target_id=body.target_family_id,source_ids=body.source_family_ids,actor_user_id=actor.user_id)
            payload=_jsonable(out)
            _audit_outbox(conn,request_actor,action='FAMILY_MERGED',entity_type='Family',entity_id=body.target_family_id,
                          new=payload,reason=body.reason.strip())
            return 200,payload
        return _mutate(services=services,actor=actor,key=key,operation='SCHOOLING_MERGE_FAMILIES',payload=body.model_dump(mode='json'),action=action).body
    except Exception as exc:_error(exc)

@router.get('/families/offline-export-rows')
def offline_family_export_rows(q: str | None = None, limit: int = Query(100, ge=1, le=1000),
                               offset: int = Query(0, ge=0), actor: ActorContext = Depends(require_school_actor),
                               services: AppServices = Depends(get_services)):
    from edusync.modules.schooling.application.documents import family_directory_rows

    _need(actor, 'families.directory.export')
    scopes = _scopes(actor, 'families.directory.export')
    with services.tenant_db.tenant_transaction(school_id=actor.school_id, user_id=actor.user_id) as conn:
        repo = PostgresSchoolingRepository(conn)
        rows = repo.list_families(actor.school_id, scopes=scopes, q=q, enrolled_only=True, limit=limit+1, offset=offset)
        school = _school_identity(conn, actor.school_id)
    items = []
    for row, cells in zip(rows[:limit], family_directory_rows(rows[:limit])):
        contacts = [{'full_name': g.get('full_name'), 'phone': g.get('phone')} for g in row.get('guardians') or []]
        items.append({'cells': cells, 'code': row.get('code'), 'display_name': row.get('display_name'),
                      'phone': row.get('phone'), 'guardians': contacts})
    return {'items': _jsonable(items), 'limit': limit, 'offset': offset,
            'has_more': len(rows) > limit, 'school_name': school.get('name'), 'school': _printed_identity(school)}


@router.get('/families/offline-details')
def offline_family_details(limit: int = Query(25, ge=1, le=50), offset: int = Query(0, ge=0),
                           actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services)):
    _need(actor, 'families.read')
    scopes = _scopes(actor, 'families.read')
    with services.tenant_db.tenant_transaction(school_id=actor.school_id, user_id=actor.user_id) as conn:
        repo = PostgresSchoolingRepository(conn)
        families = repo.list_families(actor.school_id, scopes=scopes, limit=limit + 1, offset=offset)
        profiles = [repo.get_family(actor.school_id, family['id'], scopes=scopes) for family in families[:limit]]
    return {'items': _jsonable([profile for profile in profiles if profile]), 'limit': limit,
            'offset': offset, 'has_more': len(families) > limit}


@router.get('/families/{family_id}')
def family_profile(family_id:UUID,actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
    _need(actor,'families.read');scopes=_scopes(actor,'families.read')
    with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as conn:
        item=PostgresSchoolingRepository(conn).get_family(actor.school_id,family_id,scopes=scopes)
        if not item:raise HTTPException(status_code=404,detail='Foyer introuvable')
        return _jsonable(item)

@router.get('/enrollment-benefits')
def enrollment_benefits(family_id:UUID|None=None,actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
    """Desktop preview_family_enrollment: which benefit policies are enabled this year (rate, threshold, limits) and, when
    the staff-child policy is on, the active staff members a child can be linked to. The beneficiary stays a manual choice.

    Owner request 2026-11-06: the form adapts to each school's policy. With ``family_id`` the answer also gives the
    family's enrolled children and its current large-family beneficiaries, and each agent's current beneficiaries, so
    the screen offers a benefit only when the school's rule allows it (the server still refuses anything else)."""
    if not any(c in actor.permissions for c in ('enrollments.create','enrollments.reenroll')):
        raise HTTPException(status_code=403,detail="Permission refusée")
    with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as conn:
        repo=PostgresSchoolingRepository(conn);year=repo.active_year(actor.school_id)
        if not year: return {"large_family":None,"staff_child":None,"staff":[]}
        from edusync.shared.domain.fee_codes import same_fee
        fee_types=[(r._mapping['code'],r._mapping['label']) for r in conn.execute(text("SELECT code,label FROM fee_types WHERE school_id=:s ORDER BY code"),{"s":actor.school_id}).all()]
        label_of=lambda c:next((l for code,l in fee_types if code==c),None) or next((l for code,l in fee_types if same_fee(c,code)),c)
        def view(p):
            if not p: return None
            free,most=int(p.get('free_beneficiaries') or 0),int(p.get('max_beneficiaries') or 0)
            # Desktop: large family limit = free or max beneficiaries; staff child limit = max or free beneficiaries.
            limit=(free or most) if p['benefit_type']=='LARGE_FAMILY' else (most or free)
            codes=[c for c in (p.get('applies_to_fee_codes') or [p.get('applies_to_fee_code')]) if c]
            return {"min_children":int(p.get('min_children') or 0),"beneficiary_limit":limit,"per_group":bool(p.get('per_group')),
                    "discount_percent":"100" if free>0 else str(p.get('discount_percent') or 0),"fee_code":p.get('applies_to_fee_code') or 'SCOLARITE',
                    "fee_codes":codes or ['SCOLARITE'],
                    # Words for the screen: the school's own fee labels; no code at all means every fee.
                    "fee_labels":list(dict.fromkeys(label_of(c) for c in codes)) if codes else [],"all_fees":not codes}
        large=repo.benefit_policy(actor.school_id,year['id'],'LARGE_FAMILY');staff=repo.benefit_policy(actor.school_id,year['id'],'STAFF_CHILD')
        large_view=view(large)
        if large_view is not None:
            large_view["family_enrolled_children"]=repo.count_family_enrolled_children(actor.school_id,family_id,year['id']) if family_id else 0
            large_view["family_beneficiaries"]=repo.count_benefits(actor.school_id,year['id'],'LARGE_FAMILY',family_id=family_id) if family_id else 0
        members=[] if not staff else [dict(r._mapping) for r in conn.execute(text("""SELECT m.id,trim(concat_ws(' ',m.last_name,m.middle_name,m.first_name)) AS full_name,m.employee_no,
              (SELECT count(*) FROM student_benefits b WHERE b.school_id=m.school_id AND b.academic_year_id=:y AND b.kind='STAFF_CHILD'
                AND b.active AND b.source_reference=m.id::text) AS beneficiaries
            FROM staff_members m WHERE m.school_id=:s AND m.status='ACTIVE' ORDER BY m.last_name,m.first_name"""),{"s":actor.school_id,"y":year['id']}).all()]
        # Owner report 2026-11-08: when the choice is not offered, the form says why (never a silent absence).
        notice=None
        if large_view is None:
            other=conn.execute(text("""SELECT p.enabled,y.label,y.id=:y AS this_year FROM school_benefit_policies p JOIN academic_years y ON y.id=p.academic_year_id
                WHERE p.school_id=:s AND p.benefit_type='LARGE_FAMILY' ORDER BY (y.id=:y) DESC,p.enabled DESC LIMIT 1"""),{"s":actor.school_id,"y":year['id']}).mappings().first()
            if other and other['this_year']:notice=f"La politique « Famille nombreuse » est désactivée pour {year['label']} (Paramètres → Avantages)."
            elif other and other['enabled']:notice=f"La politique « Famille nombreuse » est réglée pour {other['label']}, pas pour l’année en cours {year['label']} (Paramètres → Avantages)."
        return _jsonable({"large_family":large_view,"large_family_notice":notice,"staff_child":view(staff),"staff":members})

class _PreviewRollback(Exception):
    def __init__(self,result):super().__init__('preview');self.result=result

def _enroll_and_settle(conn,request_actor,actor:ActorContext,body:FamilyEnrollmentBody,*,key:str,waivers:dict[int,dict]|None=None,settle:bool=True):
    """Atomic enrollment (owner report 2026-11-06): pupils, charges AND payment of the enrollment conditions in one
    transaction. Any refusal (unpaid conditions, validation, cash closed) rolls the whole family back."""
    from edusync.modules.schooling.application.admission_settlement import ConditionsNotPaid,basket_lines,conditions_due,fmt_totals
    from decimal import Decimal as _D
    cap='enrollments.reenroll' if any(c.student_id for c in body.children) else 'enrollments.create'
    repo=PostgresSchoolingRepository(conn);svc=SchoolingService(repo,school_id=actor.school_id,actor_user_id=actor.user_id,permitted_scopes=_scopes(actor,cap))
    children=[x.model_dump(mode='python') for x in body.children]
    waivers=dict(waivers or {})
    for i,c in enumerate(children):
        reason=(c.pop('condition_waiver',None) or '').strip()
        if reason and i not in waivers:
            if 'finance.decisions.create' not in actor.permissions:
                raise PermissionError("La dérogation aux conditions d’inscription est accordée par la direction : enregistrez un dossier en attente pour qu’elle l’accorde.")
            waivers[i]={'reason':reason,'by':str(actor.user_id),'at':datetime.utcnow().isoformat(timespec='seconds')+'Z'}
    payload=svc.enroll_family_batch(family_id=body.family_id,household_query=body.household_query,household_confidence=body.household_confidence,primary_guardian=body.primary_guardian.model_dump(mode='python') if body.primary_guardian else None,additional_guardians=[x.model_dump(mode='python') for x in body.additional_guardians],children=children,admission_notes=body.admission_notes)
    # Desktop generate_charges_for_enrollment: a validated enrollment receives the due charges of its class schedule.
    fees=PostgresFeeScheduleRepository(conn)
    payload['charges_created']=sum(fees.generate_charges_for_enrollment(actor.school_id,UUID(str(e)))[0] for e in payload.get('enrollment_ids',[]))
    due=conditions_due(conn,actor.school_id,[{'index':i,'enrollment_id':e,'child':children[i]} for i,e in enumerate(payload.get('enrollment_ids',[]))],
                       policy=repo.enrollment_policy(actor.school_id),waivers=waivers)
    payload['conditions']=due;payload['waivers']=[{'index':i,**w} for i,w in sorted(waivers.items())]
    if not settle:return payload
    if due.get('blocked'):raise ConditionsNotPaid(due['blocked_message'])
    if due['requires_payment']:
        totals={k:_D(v) for k,v in due['totals'].items()}
        if body.payment is None:
            raise ConditionsNotPaid(f"Conditions d’inscription à payer : {fmt_totals(totals)}. Aucun enfant n’a été inscrit : encaissez ces frais à l’étape « Paiement », ou enregistrez un dossier en attente de paiement.")
        if 'finance.checkout.collect' not in actor.permissions:
            raise PermissionError("Vous ne pouvez pas encaisser : enregistrez un dossier en attente, le caissier encaissera et inscrira en une seule opération.")
        from edusync.adapters.postgres_finance_checkout import PostgresFinanceCheckoutRepository
        basket=PostgresFinanceCheckoutRepository(conn).family_collect(actor.school_id,actor.user_id,actor.membership_id,UUID(payload['family_id']),basket_lines(due),
                                                                      f'{key}:admission',body.payment.mode,body.payment.reference)
        paid={}
        for l in basket.get('lines',[]):paid[l['currency']]=paid.get(l['currency'],_D('0'))+_D(str(l['amount']))
        if any(paid.get(c,_D('0'))<a for c,a in totals.items()):
            raise ConditionsNotPaid("Paiement incomplet des conditions d’inscription : aucun enfant n’a été inscrit.")
        payload['admission_payment']=basket
    return payload

@router.post('/enrollments/family/preview')
def preview_family_enrollment(body:FamilyEnrollmentBody,actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
    """Dry run of the atomic enrollment: same validations, same charges, same conditions — then everything is rolled
    back. The form shows, child by child with the class, what the school requires now and the family total."""
    cap='enrollments.reenroll' if any(c.student_id for c in body.children) else 'enrollments.create';_need(actor,cap)
    try:
        with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as conn:
            out=_enroll_and_settle(conn,actor,actor,body,key='preview',settle=False)
            raise _PreviewRollback({'conditions':out['conditions'],'waivers':out['waivers'],'count':out.get('count'),
                                    'can_collect':'finance.checkout.collect' in actor.permissions,'can_waive':'finance.decisions.create' in actor.permissions})
    except _PreviewRollback as r:return _jsonable(r.result)
    except Exception as exc:_error(exc)

class _ClassPreview(Exception):
    def __init__(self,result):self.result=result

@router.get('/enrollments/offline-admission')
def offline_admission(actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
    """Offline enrollment (owner, 2026-11-08: « l'inscription doit être faite offline, en attente »). For each class of the
    active year, what a NEW pupil must pay at enrollment — computed by the SAME dry run as the preview (charges generated,
    conditions, missing fees), then rolled back. The device keeps it to show the amounts without network; the server
    re-checks everything when the enrollment is replayed with its Idempotency-Key."""
    _need(actor,'enrollments.create')
    from datetime import datetime as _dt,timezone as _tz
    items=[]
    try:
        with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as conn:
            repo=PostgresSchoolingRepository(conn);policy=repo.enrollment_policy(actor.school_id)
            rows=conn.execute(text("""SELECT c.id,c.label FROM school_classes c JOIN academic_years y ON y.id=c.academic_year_id AND y.school_id=c.school_id
                WHERE c.school_id=:s AND c.enabled AND y.status='ACTIVE' ORDER BY c.label"""),{"s":actor.school_id}).mappings().all()
            for r in rows:
                body=FamilyEnrollmentBody(household_confidence='NONE',primary_guardian=GuardianInput(full_name='Copie hors connexion'),
                                          children=[ChildInput(last_name='HORS',middle_name='CONNEXION',first_name='Calcul',class_id=r['id'],gender='F')])
                try:
                    with conn.begin_nested():
                        due=_enroll_and_settle(conn,actor,actor,body,key='offline-pack',settle=False)['conditions']
                        raise _ClassPreview(due)
                except _ClassPreview as p:
                    c=(p.result.get('children') or [{}])[0]
                    items.append({'class_id':str(r['id']),'class_label':r['label'],'available':True,
                                  'items':[{'label':i['label'],'currency':i['currency'],'amount':str(i['amount'])} for i in c.get('items',[])],
                                  'totals':c.get('totals',{}),'missing':c.get('missing',[]),'configured':bool(c.get('configured'))})
                except Exception as exc:  # a class that refuses new pupils (closed, full…) is marked, never guessed
                    items.append({'class_id':str(r['id']),'class_label':r['label'],'available':False,'reason':str(exc)[:240],'items':[],'totals':{},'missing':[],'configured':False})
            raise _PreviewRollback({'generated_at':_dt.now(_tz.utc).isoformat(),'classes':items,
                                    'policy':{'conditions_exempt_staff_children':bool(policy.get('conditions_exempt_staff_children')),
                                              'conditions_exempt_benefit_beneficiaries':bool(policy.get('conditions_exempt_benefit_beneficiaries'))},
                                    'can_collect':'finance.checkout.collect' in actor.permissions})
    except _PreviewRollback as r:return _jsonable(r.result)
    except Exception as exc:_error(exc)

@router.post('/enrollments/family',status_code=201)
def enroll_family(body:FamilyEnrollmentBody,response:Response,idempotency_key:str|None=Header(None,alias='Idempotency-Key'),actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
    cap='enrollments.reenroll' if any(c.student_id for c in body.children) else 'enrollments.create';_need(actor,cap);key=_key(idempotency_key)
    try:
        def action(conn,request_actor):
            payload=_enroll_and_settle(conn,request_actor,actor,body,key=key)
            fid=UUID(payload['family_id']);_audit_outbox(conn,request_actor,action='FAMILY_ENROLLMENT_COMPLETED',entity_type='Family',entity_id=fid,new=payload);return 201,payload
        result=_mutate(services=services,actor=actor,key=key,operation='SCHOOLING_FAMILY_ENROLLMENT',payload=body.model_dump(mode='json'),action=action);response.status_code=result.status_code;return result.body
    except Exception as exc:_error(exc)

# ---------------------------------------------------------------- dossiers « en attente de paiement » (2026-11-06)
_DOSSIER_READERS=('enrollments.create','enrollments.reenroll','finance.checkout.collect','finance.decisions.create')

def _dossier_label(body:FamilyEnrollmentBody)->str:
    if body.primary_guardian:return f"Foyer de {body.primary_guardian.full_name}"[:200]
    c=body.children[0];return (f"Foyer {c.last_name or ''} {c.middle_name or ''}".strip() if c.last_name else 'Réinscription')[:200]

def _dossier(conn,school_id,dossier_id,*,lock=False):
    sql=("SELECT * FROM enrollment_dossiers WHERE school_id=:s AND id=:i FOR UPDATE" if lock else "SELECT * FROM enrollment_dossiers WHERE school_id=:s AND id=:i")
    r=conn.execute(text(sql),{"s":school_id,"i":dossier_id}).mappings().first()
    if not r:raise LookupError("Dossier d’inscription introuvable")
    return dict(r)

def _dossier_out(d:dict)->dict:
    return _jsonable({k:d[k] for k in ('id','status','label','children_count','totals','waivers','created_at','completed_at','family_id','cancel_reason','version')}|{'payload':d['payload']})

@router.post('/enrollment-dossiers',status_code=201)
def create_enrollment_dossier(body:FamilyEnrollmentBody,idempotency_key:str|None=Header(None,alias='Idempotency-Key'),actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
    """The form is kept without enrolling anybody; it is validated now (dry run) so the cashier only has to collect."""
    cap='enrollments.reenroll' if any(c.student_id for c in body.children) else 'enrollments.create';_need(actor,cap)
    data=body.model_dump(mode='json');data['payment']=None
    requested=[{'index':i,'reason':c.get('condition_waiver'),'requested_by':str(actor.user_id)} for i,c in enumerate(data['children']) if c.get('condition_waiver')]
    for c in data['children']:c['condition_waiver']=None
    # The rollback exception must leave the transaction block, otherwise the dry run would be committed (2026-11-07).
    try:
        with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as conn:
            _enroll_and_settle(conn,actor,actor,FamilyEnrollmentBody.model_validate(data),key='dossier',settle=False);raise _PreviewRollback(None)
    except _PreviewRollback:pass
    except Exception as exc:_error(exc)
    def action(conn,request_actor):
        year=PostgresSchoolingRepository(conn).active_year(actor.school_id)
        if not year:raise ValueError("Aucune année scolaire active")
        import json as _json
        r=conn.execute(text("""INSERT INTO enrollment_dossiers(school_id,academic_year_id,label,children_count,payload,waivers,created_by)
            VALUES(:s,:y,:l,:n,CAST(:p AS jsonb),CAST(:w AS jsonb),:u) RETURNING *"""),{"s":actor.school_id,"y":year['id'],"l":_dossier_label(body),"n":len(body.children),
            "p":_json.dumps(data),"w":_json.dumps([{**w,'status':'REQUESTED'} for w in requested]),"u":actor.user_id}).mappings().first()
        _audit_outbox(conn,replace(actor,correlation_id=uuid4()),action='ENROLLMENT_DOSSIER_CREATED',entity_type='EnrollmentDossier',entity_id=r['id'],new={'label':r['label'],'children':len(body.children)})
        if requested:
            from edusync.modules.alerts.application.school_alerts import waiver_requested
            names=[' '.join(x for x in (body.children[w['index']].last_name,body.children[w['index']].first_name) if x) or f"enfant {w['index']+1}" for w in requested]
            waiver_requested(conn,school_id=actor.school_id,dossier_label=r['label'],child_names=names,dossier_id=r['id'],actor_user_id=actor.user_id)
        return 201,_jsonable(_dossier_out(dict(r)))
    try:
        # Offline (owner, 2026-11-08): a dossier recorded without network is replayed with its Idempotency-Key — the same
        # key gives the same dossier, never a second one.
        if idempotency_key:
            return _mutate(services=services,actor=actor,key=_key(idempotency_key),operation='SCHOOLING_ENROLLMENT_DOSSIER',payload=body.model_dump(mode='json'),action=action).body
        with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as conn:
            return action(conn,actor)[1]
    except Exception as exc:_error(exc)

@router.get('/enrollment-dossiers')
def list_enrollment_dossiers(status:Literal['PENDING','COMPLETED','CANCELLED']='PENDING',actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
    if not any(c in actor.permissions for c in _DOSSIER_READERS):raise HTTPException(status_code=403,detail="Permission refusée")
    with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as conn:
        rows=conn.execute(text("SELECT * FROM enrollment_dossiers WHERE school_id=:s AND status=:st ORDER BY created_at DESC LIMIT 200"),{"s":actor.school_id,"st":status}).mappings().all()
        return {"items":[_dossier_out(dict(r)) for r in rows]}

def _approved_waivers(d:dict)->dict[int,dict]:
    return {int(w['index']):w for w in (d.get('waivers') or []) if w.get('status')=='APPROVED'}

@router.get('/enrollment-dossiers/{dossier_id}/preview')
def preview_enrollment_dossier(dossier_id:UUID,actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
    if not any(c in actor.permissions for c in _DOSSIER_READERS):raise HTTPException(status_code=403,detail="Permission refusée")
    try:
        with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as conn:
            d=_dossier(conn,actor.school_id,dossier_id)
            body=FamilyEnrollmentBody.model_validate(d['payload'])
            out=_enroll_and_settle(conn,actor,actor,body,key='preview',waivers=_approved_waivers(d),settle=False)
            raise _PreviewRollback({'dossier':_dossier_out(d),'conditions':out['conditions'],'can_collect':'finance.checkout.collect' in actor.permissions,
                                    'can_waive':'finance.decisions.create' in actor.permissions})
    except _PreviewRollback as r:return _jsonable(r.result)
    except Exception as exc:_error(exc)

class DossierWaiver(BaseModel):
    index:int=Field(ge=0,le=19)
    reason:str|None=Field(default=None,min_length=5,max_length=300)   # None removes the waiver
    expected_version:int=Field(ge=1)

@router.post('/enrollment-dossiers/{dossier_id}/waivers')
def set_dossier_waiver(dossier_id:UUID,body:DossierWaiver,actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
    """Direction waiver of the enrollment conditions for one child of a pending dossier (reason, author, date)."""
    _need(actor,'finance.decisions.create')
    try:
        with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as conn:
            d=_dossier(conn,actor.school_id,dossier_id,lock=True)
            if d['status']!='PENDING':raise ValueError("Ce dossier n’est plus en attente")
            if d['version']!=body.expected_version:raise OptimisticConcurrencyError("Dossier modifié par une autre session ; rechargez")
            if body.index>=d['children_count']:raise ValueError("Enfant introuvable dans ce dossier")
            waivers=[w for w in (d['waivers'] or []) if int(w['index'])!=body.index]
            if body.reason:waivers.append({'index':body.index,'reason':body.reason.strip(),'status':'APPROVED','by':str(actor.user_id),'at':datetime.utcnow().isoformat(timespec='seconds')+'Z'})
            import json as _json
            r=conn.execute(text("UPDATE enrollment_dossiers SET waivers=CAST(:w AS jsonb),version=version+1,updated_at=now() WHERE id=:i RETURNING *"),
                           {"w":_json.dumps(sorted(waivers,key=lambda w:int(w['index']))),"i":dossier_id}).mappings().first()
            _audit_outbox(conn,replace(actor,correlation_id=uuid4()),action='ENROLLMENT_CONDITION_WAIVER' if body.reason else 'ENROLLMENT_CONDITION_WAIVER_REMOVED',entity_type='EnrollmentDossier',entity_id=dossier_id,
                          new={'index':body.index,'reason':body.reason},reason=body.reason)
            return _dossier_out(dict(r))
    except Exception as exc:_error(exc)

class DossierComplete(BaseModel):
    payment:AdmissionPayment|None=None
    expected_version:int=Field(ge=1)

@router.post('/enrollment-dossiers/{dossier_id}/complete',status_code=201)
def complete_enrollment_dossier(dossier_id:UUID,body:DossierComplete,response:Response,idempotency_key:str|None=Header(None,alias='Idempotency-Key'),actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
    """Cashier: collect the conditions and enroll the dossier's children in ONE transaction (all or nothing)."""
    key=_key(idempotency_key)
    try:
        def action(conn,request_actor):
            d=_dossier(conn,actor.school_id,dossier_id,lock=True)
            if d['status']!='PENDING':raise ValueError("Ce dossier n’est plus en attente : il a déjà été inscrit ou annulé")
            if d['version']!=body.expected_version:raise OptimisticConcurrencyError("Dossier modifié par une autre session ; rechargez")
            enroll=FamilyEnrollmentBody.model_validate({**d['payload'],'payment':body.payment.model_dump() if body.payment else None})
            _need(actor,'enrollments.reenroll' if any(c.student_id for c in enroll.children) else 'enrollments.create')
            payload=_enroll_and_settle(conn,request_actor,actor,enroll,key=key,waivers=_approved_waivers(d))
            conn.execute(text("""UPDATE enrollment_dossiers SET status='COMPLETED',completed_by=:u,completed_at=now(),family_id=:f,version=version+1,updated_at=now()
                WHERE id=:i"""),{"u":actor.user_id,"f":payload['family_id'],"i":dossier_id})
            payload['dossier_id']=str(dossier_id)
            _audit_outbox(conn,request_actor,action='FAMILY_ENROLLMENT_COMPLETED',entity_type='Family',entity_id=UUID(payload['family_id']),new=payload)
            return 201,payload
        result=_mutate(services=services,actor=actor,key=key,operation='SCHOOLING_DOSSIER_COMPLETION',payload={'dossier':str(dossier_id),**body.model_dump(mode='json')},action=action)
        response.status_code=result.status_code;return result.body
    except Exception as exc:_error(exc)

class DossierCancel(BaseModel):
    reason:str=Field(min_length=3,max_length=300)
    expected_version:int=Field(ge=1)

@router.post('/enrollment-dossiers/{dossier_id}/cancel')
def cancel_enrollment_dossier(dossier_id:UUID,body:DossierCancel,actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
    if not any(c in actor.permissions for c in ('enrollments.create','enrollments.reenroll','finance.checkout.collect')):raise HTTPException(status_code=403,detail="Permission refusée")
    try:
        with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as conn:
            d=_dossier(conn,actor.school_id,dossier_id,lock=True)
            if d['status']!='PENDING':raise ValueError("Ce dossier n’est plus en attente")
            if d['version']!=body.expected_version:raise OptimisticConcurrencyError("Dossier modifié par une autre session ; rechargez")
            r=conn.execute(text("""UPDATE enrollment_dossiers SET status='CANCELLED',cancelled_by=:u,cancelled_at=now(),cancel_reason=:r,version=version+1,updated_at=now()
                WHERE id=:i RETURNING *"""),{"u":actor.user_id,"r":body.reason.strip(),"i":dossier_id}).mappings().first()
            _audit_outbox(conn,replace(actor,correlation_id=uuid4()),action='ENROLLMENT_DOSSIER_CANCELLED',entity_type='EnrollmentDossier',entity_id=dossier_id,new={'reason':body.reason},reason=body.reason)
            return _dossier_out(dict(r))
    except Exception as exc:_error(exc)

@router.patch('/students/{student_id}')
def patch_student(student_id:UUID,body:StudentPatch,if_match:str|None=Header(None,alias='If-Match'),idempotency_key:str|None=Header(None,alias='Idempotency-Key'),actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
    capability='students.identity.update' if any(getattr(body,x) is not None for x in ('last_name','middle_name','first_name')) else 'students.profile.complete'
    _need(actor,capability)
    if capability=='students.identity.update' and any(getattr(body,x) is not None for x in ('gender','birth_date','birth_place','nationality','address','previous_school','photo_url','notes')):
        raise HTTPException(status_code=422,detail='Séparez la correction d’identité des modifications du profil élève')
    scopes=_scopes(actor,capability);expected=_expected(if_match);key=_key(idempotency_key)
    try:
        def action(conn,request_actor):
            repo=PostgresSchoolingRepository(conn);old=repo.get_student(actor.school_id,student_id,scopes=scopes)
            if not old: raise LookupError('Élève introuvable dans votre périmètre')
            out=repo.update_student(actor.school_id,student_id,expected_version=expected,patch=body.model_dump(exclude_none=True));payload=_jsonable(out);_audit_outbox(conn,request_actor,action='STUDENT_PROFILE_UPDATED',entity_type='Student',entity_id=student_id,old=_jsonable(old),new=payload);return 200,payload
        return _mutate(services=services,actor=actor,key=key,operation='SCHOOLING_UPDATE_STUDENT',payload={**body.model_dump(mode='json'),'id':str(student_id),'expected':expected},action=action).body
    except Exception as exc:_error(exc)

@router.post('/students/{student_id}/abandon')
def abandon(student_id:UUID,body:LifecycleBody,if_match:str|None=Header(None,alias='If-Match'),idempotency_key:str|None=Header(None,alias='Idempotency-Key'),actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
    return _lifecycle('students.lifecycle.abandon','ABANDON',student_id,body,if_match,idempotency_key,actor,services)

@router.post('/students/{student_id}/suspend')
def suspend(student_id:UUID,body:LifecycleBody,if_match:str|None=Header(None,alias='If-Match'),idempotency_key:str|None=Header(None,alias='Idempotency-Key'),actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
    """G-SCO-5 — Desktop change_student_status SUSPENSION (future unpaid charges neutralized, reversible)."""
    return _lifecycle('students.lifecycle.suspend','SUSPEND',student_id,body,if_match,idempotency_key,actor,services)

@router.post('/students/{student_id}/transfer')
def transfer(student_id:UUID,body:LifecycleBody,if_match:str|None=Header(None,alias='If-Match'),idempotency_key:str|None=Header(None,alias='Idempotency-Key'),actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
    return _lifecycle('students.lifecycle.transfer','TRANSFER',student_id,body,if_match,idempotency_key,actor,services)

@router.post('/students/{student_id}/reintegrate')
def reintegrate(student_id:UUID,body:LifecycleBody,if_match:str|None=Header(None,alias='If-Match'),idempotency_key:str|None=Header(None,alias='Idempotency-Key'),actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
    return _lifecycle('students.lifecycle.reintegrate','REINTEGRATE',student_id,body,if_match,idempotency_key,actor,services)

def _lifecycle(capability,event,student_id,body,if_match,idempotency_key,actor,services):
    _need(actor,capability);scopes=_scopes(actor,capability);expected=_expected(if_match);key=_key(idempotency_key)
    try:
        def action(conn,request_actor):
            repo=PostgresSchoolingRepository(conn);old=repo.get_student(actor.school_id,student_id,scopes=scopes)
            if not old: raise LookupError('Élève introuvable dans votre périmètre')
            out=repo.change_status(actor.school_id,student_id,expected_version=expected,event_type=event,effective_date=body.effective_date,reason=body.reason,actor_user_id=actor.user_id,destination=body.destination);payload=_jsonable(out);_audit_outbox(conn,request_actor,action=f'STUDENT_{event}',entity_type='Student',entity_id=student_id,old=_jsonable(old),new=payload,reason=body.reason)
            from edusync.modules.alerts.application.school_alerts import student_left
            student_left(conn,school_id=actor.school_id,student_id=student_id,event=event,reason=body.reason,actor_user_id=actor.user_id);return 200,payload
        return _mutate(services=services,actor=actor,key=key,operation=f'SCHOOLING_{event}',payload={**body.model_dump(mode='json'),'id':str(student_id),'expected':expected},action=action).body
    except Exception as exc:_error(exc)

@router.patch('/families/{family_id}')
def patch_family(family_id:UUID,body:FamilyPatch,if_match:str|None=Header(None,alias='If-Match'),idempotency_key:str|None=Header(None,alias='Idempotency-Key'),actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
    # phone, e-mail and address may also be completed by whoever adds a responsible (owner, 2026-12-19: the SECRÉTARIAT);
    # the name, the notes and merging families keep families.update
    contact_only=set(body.model_dump(exclude_none=True))<={'phone','email','address'}
    right='families.responsibles.add' if contact_only and 'families.update' not in actor.permissions else 'families.update'
    _need(actor,right);scopes=_scopes(actor,right);expected=_expected(if_match);key=_key(idempotency_key)
    try:
        def action(conn,request_actor):
            repo=PostgresSchoolingRepository(conn);old=repo.get_family(actor.school_id,family_id,scopes=scopes);patch=body.model_dump(exclude_none=True)
            if not old: raise LookupError('Foyer introuvable dans votre périmètre')
            _require_whole_family_scope(repo,actor.school_id,family_id,scopes)
            if 'display_name' in patch:patch['display_name_origin']='MANUAL_OVERRIDE'
            out=repo.update_family(actor.school_id,family_id,expected_version=expected,patch=patch);payload=_jsonable(out);_audit_outbox(conn,request_actor,action='FAMILY_UPDATED',entity_type='Family',entity_id=family_id,old=_jsonable(old),new=payload);return 200,payload
        return _mutate(services=services,actor=actor,key=key,operation='SCHOOLING_UPDATE_FAMILY',payload={**body.model_dump(mode='json'),'id':str(family_id),'expected':expected},action=action).body
    except Exception as exc:_error(exc)

@router.post('/families/{family_id}/guardians',status_code=201)
def add_guardian(family_id:UUID,body:GuardianInput,response:Response,idempotency_key:str|None=Header(None,alias='Idempotency-Key'),actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
    _need(actor,'families.responsibles.add');scopes=_scopes(actor,'families.responsibles.add');key=_key(idempotency_key)
    try:
        def action(conn,request_actor):
            repo=PostgresSchoolingRepository(conn)
            if not repo.get_family(actor.school_id,family_id,scopes=scopes):raise LookupError('Foyer introuvable dans votre périmètre')
            _require_whole_family_scope(repo,actor.school_id,family_id,scopes)
            g=Guardian(school_id=actor.school_id,full_name=body.full_name,phone=body.phone,email=body.email,address=body.address,occupation=body.occupation,notes=body.notes);repo.create_guardian(g);link=repo.link_guardian(actor.school_id,family_id=family_id,guardian_id=g.id,role=body.role.value,is_primary=body.is_primary);repo.complete_contact(actor.school_id,family_id);payload=_jsonable(link);_audit_outbox(conn,request_actor,action='FAMILY_GUARDIAN_ADDED',entity_type='Family',entity_id=family_id,new={'guardian_id':str(g.id),**payload});return 201,{'guardian_id':str(g.id),**payload}
        result=_mutate(services=services,actor=actor,key=key,operation='SCHOOLING_ADD_GUARDIAN',payload={**body.model_dump(mode='json'),'family_id':str(family_id)},action=action);response.status_code=result.status_code;return result.body
    except Exception as exc:_error(exc)

@router.post('/students/{student_id}/class-change')
def class_change(student_id:UUID,body:ClassChangeBody,idempotency_key:str|None=Header(None,alias='Idempotency-Key'),actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
    capability='students.class.change';_need(actor,capability);scopes=_scopes(actor,capability);key=_key(idempotency_key)
    try:
        def action(conn,request_actor):
            repo=PostgresSchoolingRepository(conn);old=repo.get_student(actor.school_id,student_id,scopes=scopes)
            if not old: raise LookupError('Élève introuvable dans votre périmètre')
            target=repo.class_info(actor.school_id,body.class_id)
            if not target: raise LookupError('Classe cible introuvable')
            if not any(t=='SCHOOL' or (t=='SECTION' and str(v or '').upper()==str(target.get('section_code') or '').upper()) or (t=='CLASS' and str(v or '').upper()==str(target.get('code') or '').upper()) for t,v in scopes):
                raise PermissionError('Classe cible hors de votre périmètre')
            out=repo.change_class(actor.school_id,student_id,target_class_id=body.class_id,effective_date=body.effective_date,reason=body.reason,actor_user_id=actor.user_id);payload=_jsonable(out);_audit_outbox(conn,request_actor,action='STUDENT_CLASS_CHANGED',entity_type='Student',entity_id=student_id,old={'class_id':str((old.get('enrollments') or [{}])[0].get('class_id') or '')},new=payload,reason=body.reason);return 200,payload
        return _mutate(services=services,actor=actor,key=key,operation='SCHOOLING_CLASS_CHANGE',payload={**body.model_dump(mode='json'),'id':str(student_id)},action=action).body
    except PermissionError as exc: raise HTTPException(status_code=403,detail=str(exc)) from exc
    except Exception as exc:_error(exc)

@router.delete('/families/{family_id}/guardians/{guardian_id}')
def remove_guardian(family_id:UUID,guardian_id:UUID,idempotency_key:str|None=Header(None,alias='Idempotency-Key'),actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
    capability='families.responsibles.remove';_need(actor,capability);scopes=_scopes(actor,capability);key=_key(idempotency_key)
    try:
        def action(conn,request_actor):
            repo=PostgresSchoolingRepository(conn)
            if not repo.get_family(actor.school_id,family_id,scopes=scopes): raise LookupError('Foyer introuvable dans votre périmètre')
            _require_whole_family_scope(repo,actor.school_id,family_id,scopes)
            out=repo.end_guardian_link(actor.school_id,family_id=family_id,guardian_id=guardian_id);payload=_jsonable(out);_audit_outbox(conn,request_actor,action='FAMILY_GUARDIAN_ENDED',entity_type='Family',entity_id=family_id,new=payload);return 200,payload
        return _mutate(services=services,actor=actor,key=key,operation='SCHOOLING_END_GUARDIAN',payload={'family_id':str(family_id),'guardian_id':str(guardian_id)},action=action).body
    except Exception as exc:_error(exc)

def _school_identity(conn,school_id:UUID)->dict[str,Any]:
    school=PostgresSchoolRepository(conn).get(school_id)
    if not school:return {'name':'École'}
    logo_key=conn.execute(text("SELECT logo_object_key FROM school_branding WHERE school_id=:sid"),{'sid':str(school_id)}).scalar_one_or_none()
    from edusync.modules.documents.application.identity import apply_document_preferences   # motto, signatory, logo choice
    return apply_document_preferences(conn,{'id':str(school_id),'name':school.name,'logo_object_key':logo_key,'email':school.email,'phone':school.phone,'address':school.address,'city':school.city,'province':school.province})

def _printed_identity(school:dict[str,Any])->dict[str,Any]:
    # Offline lists are drawn in the browser (owner, 2026-12-08): same letterhead text as the server PDFs, no storage key.
    return {k:school.get(k) for k in ('name','address','city','province','phone','email','motto')}

def _school_name(conn,school_id:UUID)->str:
    return _school_identity(conn,school_id).get('name') or 'École'

def _export_filters(repo:PostgresSchoolingRepository,*,q:str|None,academic_year_id:UUID|None,section_id:UUID|None,class_id:UUID|None,status:str|None,gender:str|None,all_years:bool)->list[str]:
    if all_years: year_label='Tout l’historique'
    elif academic_year_id:
        y=repo.connection.execute(text('SELECT label FROM academic_years WHERE school_id=:sid AND id=:id'),{'sid':repo.connection.execute(text('SELECT current_setting(\'app.current_school_id\', true)')).scalar_one_or_none(),'id':academic_year_id}).first()
        year_label=str(y[0]) if y else 'Année sélectionnée'
    else:
        year=repo.active_year(UUID(str(repo.connection.execute(text("SELECT current_setting('app.current_school_id', true)")).scalar_one()))) if repo.connection.execute(text("SELECT current_setting('app.current_school_id', true)")).scalar_one_or_none() else None
        year_label=str((year or {}).get('label') or 'Année active')
    out=[f'Année : {year_label}']
    if section_id: out.append('Section : sélectionnée')
    else: out.append('Section : Toutes')
    if class_id: out.append('Classe : sélectionnée')
    else: out.append('Classe : Toutes')
    out.append(f'Statut : {status or "Tous"}')
    out.append(f'Sexe : {gender or "M/F"}')
    if q: out.append(f'Recherche : {q}')
    return out

STUDENT_KIND_FR={'NEW':'Nouvelles inscriptions','REENROLLMENT':'Réinscriptions','STAFF_CHILD':'Enfants d’agents','MOVED':'Abandons et transferts','TO_COMPLETE':'Dossiers à compléter'}

@router.get('/exports/students.pdf')
def export_students_pdf(q:str|None=None,academic_year_id:UUID|None=None,section_id:UUID|None=None,class_id:UUID|None=None,status:str|None=None,gender:Literal['M','F']|None=None,all_years:bool=False,option_id:UUID|None=None,kind:Literal['NEW','REENROLLMENT','STAFF_CHILD','MOVED','TO_COMPLETE']|None=None,actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
    _need(actor,'students.directory.export');scopes=_scopes(actor,'students.directory.export')
    with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as conn:
        repo=PostgresSchoolingRepository(conn);rows=repo.list_students(actor.school_id,scopes=scopes,q=q,class_id=class_id,section_id=section_id,academic_year_id=academic_year_id,gender=gender,status=status,all_years=all_years,option_id=option_id,kind=kind,limit=1000,offset=0)
        filters=[]
        if all_years: filters.append('Périmètre : tout l’historique')
        else:
            year=repo.active_year(actor.school_id) if academic_year_id is None else conn.execute(text('SELECT label FROM academic_years WHERE school_id=:sid AND id=:id'),{'sid':actor.school_id,'id':academic_year_id}).mappings().first()
            filters.append(f"Année : {(year or {}).get('label','Année sélectionnée')}")
        filters += [f"Section : {'sélectionnée' if section_id else 'Toutes'}",f"Classe : {'sélectionnée' if class_id else 'Toutes'}",f"Option : {'sélectionnée' if option_id else 'Toutes'}",f"Statut : {status or 'Tous'}",f"Sexe : {gender or 'M/F'}"]
        if kind:filters.append(f'Liste : {STUDENT_KIND_FR[kind]}')
        if q:filters.append(f'Recherche : {q}')
        data=student_directory_pdf(school=_school_identity(conn,actor.school_id),rows=rows,filters=filters)
        archive_generated(conn,actor,data=data,fmt='PDF',required_capability='students.directory.export',document_code='students.directory',title='Annuaire des élèves',file_name='annuaire_eleves.pdf',academic_year_id=academic_year_id if 'students.directory'!='students.profile' else None)
    return StreamingResponse(BytesIO(data),media_type='application/pdf',headers={'Content-Disposition':'inline; filename="annuaire_eleves.pdf"'})

@router.get('/exports/students.xlsx')
def export_students_xlsx(q:str|None=None,academic_year_id:UUID|None=None,section_id:UUID|None=None,class_id:UUID|None=None,status:str|None=None,gender:Literal['M','F']|None=None,all_years:bool=False,option_id:UUID|None=None,kind:Literal['NEW','REENROLLMENT','STAFF_CHILD','MOVED','TO_COMPLETE']|None=None,actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
    _need(actor,'students.directory.export');scopes=_scopes(actor,'students.directory.export')
    with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as conn:
        repo=PostgresSchoolingRepository(conn);rows=repo.list_students(actor.school_id,scopes=scopes,q=q,class_id=class_id,section_id=section_id,academic_year_id=academic_year_id,gender=gender,status=status,all_years=all_years,option_id=option_id,kind=kind,limit=1000,offset=0)
        filters=[]
        if all_years:filters.append('Périmètre : tout l’historique')
        else:
            year=repo.active_year(actor.school_id) if academic_year_id is None else conn.execute(text('SELECT label FROM academic_years WHERE school_id=:sid AND id=:id'),{'sid':actor.school_id,'id':academic_year_id}).mappings().first()
            filters.append(f"Année : {(year or {}).get('label','Année sélectionnée')}")
        filters += [f"Section : {'sélectionnée' if section_id else 'Toutes'}",f"Classe : {'sélectionnée' if class_id else 'Toutes'}",f"Option : {'sélectionnée' if option_id else 'Toutes'}",f"Statut : {status or 'Tous'}",f"Sexe : {gender or 'M/F'}"]
        if kind:filters.append(f'Liste : {STUDENT_KIND_FR[kind]}')
        if q:filters.append(f'Recherche : {q}')
        data=student_directory_xlsx(school=_school_identity(conn,actor.school_id),rows=rows,filters=filters)
        archive_generated(conn,actor,data=data,fmt='XLSX',required_capability='students.directory.export',document_code='students.directory',title='Annuaire des élèves',file_name='annuaire_eleves.xlsx',academic_year_id=academic_year_id if 'students.directory'!='students.profile' else None)
    return StreamingResponse(BytesIO(data),media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',headers={'Content-Disposition':'attachment; filename="annuaire_eleves.xlsx"'})

# Register of enrollments (owner decision 2026-10-30): one business capability for PDF / Excel / print (aliases), the
# section scope applied IN the SQL query, archived like every official export. Read only.
_ENROLL_KIND = {'NEW': 'Nouvelle', 'REENROLLMENT': 'Réinscription', 'TRANSFER_IN': 'Transfert entrant'}
_ENROLL_STATUS = {'DRAFT': 'Brouillon', 'VALIDATED': 'Validée', 'CANCELLED': 'Annulée', 'COMPLETED': 'Terminée'}
_ENROLL_HEADERS = ['Matricule', 'Élève', 'Sexe', 'Classe', 'Section', 'Option', 'Type', "Date d'inscription", 'Statut']


def _enrollment_register(conn, actor, academic_year_id, section_id, class_id, status, *, offline_copy=False):
    scopes = _scopes(actor, 'enrollments.export')
    params = {'sid': str(actor.school_id), 'y': str(academic_year_id) if academic_year_id else None,
              'sec': str(section_id) if section_id else None, 'cls': str(class_id) if class_id else None, 'st': status}
    scope_sql = 'TRUE'
    if scopes and not any(t == 'SCHOOL' for t, _ in scopes):
        params['secs'] = sorted({str(v).upper() for t, v in scopes if t == 'SECTION' and v})
        params['clss'] = sorted({str(v).upper() for t, v in scopes if t == 'CLASS' and v})
        if not params['secs'] and not params['clss']:
            raise HTTPException(status_code=403, detail='Périmètre d’export absent')
        scope_sql = '(upper(ss.code)=ANY(:secs) OR upper(sc.code)=ANY(:clss))'
    rows = conn.execute(text("""SELECT s.matricule, concat_ws(' ', s.last_name, s.middle_name, s.first_name) AS student, s.gender,
            sc.label AS class_label, ss.label AS section_label, o.label AS option_label, e.enrollment_kind, e.enrolled_on, e.status, y.label AS year_label, ss.id AS section_id, sc.id AS class_id
        FROM enrollments e
        JOIN students s ON s.id=e.student_id AND s.school_id=e.school_id
        JOIN school_classes sc ON sc.id=e.class_id AND sc.school_id=e.school_id
        JOIN school_sections ss ON ss.id=sc.section_id AND ss.school_id=sc.school_id
        LEFT JOIN school_options o ON o.id=sc.option_id AND o.school_id=sc.school_id
        JOIN academic_years y ON y.id=e.academic_year_id AND y.school_id=e.school_id
        WHERE e.school_id=:sid AND ((CAST(:y AS uuid) IS NULL AND y.status='ACTIVE') OR e.academic_year_id=CAST(:y AS uuid))
          AND (CAST(:sec AS uuid) IS NULL OR ss.id=CAST(:sec AS uuid)) AND (CAST(:cls AS uuid) IS NULL OR sc.id=CAST(:cls AS uuid))
          AND (CAST(:st AS text) IS NULL OR e.status=CAST(:st AS text)) AND """ + scope_sql + """
        ORDER BY ss.label, sc.label, s.last_name, s.first_name LIMIT 5000"""), params).mappings().all()
    year = rows[0]['year_label'] if rows else None
    filters = [f"Année : {year or 'année active'}", f"Section : {'sélectionnée' if section_id else 'Toutes (de votre périmètre)'}",
               f"Classe : {'sélectionnée' if class_id else 'Toutes'}", f"Statut : {_ENROLL_STATUS.get(status, 'Tous') if status else 'Tous'}"]
    table = [[r['matricule'], r['student'], r['gender'] or '', r['class_label'], r['section_label'], r['option_label'] or '',
              _ENROLL_KIND.get(r['enrollment_kind'], r['enrollment_kind'] or ''), r['enrolled_on'].strftime('%d/%m/%Y') if r['enrolled_on'] else '',
              _ENROLL_STATUS.get(r['status'], r['status'])] for r in rows]
    if offline_copy:
        return [{'section_id': str(r['section_id']), 'class_id': str(r['class_id']), 'cells': cells} for r, cells in zip(rows, table)]
    return filters, table


@router.get('/enrollment-register/offline-copy')
def offline_enrollment_register(academic_year_id: UUID | None = None, section_id: UUID | None = None,
                                class_id: UUID | None = None, actor: ActorContext = Depends(require_school_actor),
                                services: AppServices = Depends(get_services)):
    _need(actor, 'enrollments.export')
    with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as conn:
        rows = _enrollment_register(conn, actor, academic_year_id, section_id, class_id, None, offline_copy=True)
        identity = _school_identity(conn, actor.school_id)
        return {'items': rows, 'school_name': identity.get('name'), 'school': _printed_identity(identity)}


@router.get('/exports/enrollments.pdf')
def export_enrollments_pdf(academic_year_id:UUID|None=None,section_id:UUID|None=None,class_id:UUID|None=None,status:Literal['DRAFT','VALIDATED','CANCELLED','COMPLETED']|None=None,actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
    _need(actor,'enrollments.export')
    with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as conn:
        filters,table=_enrollment_register(conn,actor,academic_year_id,section_id,class_id,status)
        data=export_schooling_pdf_bytes(school=_school_identity(conn,actor.school_id),title='Registre des inscriptions',filters=filters,headers=_ENROLL_HEADERS,rows=table)
        archive_generated(conn,actor,data=data,fmt='PDF',required_capability='enrollments.export',document_code='enrollments.register',title='Registre des inscriptions',file_name='registre_inscriptions.pdf',academic_year_id=academic_year_id)
    return StreamingResponse(BytesIO(data),media_type='application/pdf',headers={'Content-Disposition':'inline; filename="registre_inscriptions.pdf"'})

@router.get('/exports/enrollments.xlsx')
def export_enrollments_xlsx(academic_year_id:UUID|None=None,section_id:UUID|None=None,class_id:UUID|None=None,status:Literal['DRAFT','VALIDATED','CANCELLED','COMPLETED']|None=None,actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
    _need(actor,'enrollments.export')
    with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as conn:
        filters,table=_enrollment_register(conn,actor,academic_year_id,section_id,class_id,status)
        data=export_schooling_xlsx_bytes(school=_school_identity(conn,actor.school_id),title='Registre des inscriptions',filters=filters,headers=_ENROLL_HEADERS,rows=table)
        archive_generated(conn,actor,data=data,fmt='XLSX',required_capability='enrollments.export',document_code='enrollments.register',title='Registre des inscriptions',file_name='registre_inscriptions.xlsx',academic_year_id=academic_year_id)
    return StreamingResponse(BytesIO(data),media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',headers={'Content-Disposition':'attachment; filename="registre_inscriptions.xlsx"'})

@router.get('/exports/families.pdf')
def export_families_pdf(q:str|None=None,academic_year_id:UUID|None=None,enrolled_only:bool=True,contact_status:Literal['COMPLETE','TO_COMPLETE']|None=None,actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
    _need(actor,'families.directory.export');scopes=_scopes(actor,'families.directory.export')
    with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as conn:
        repo=PostgresSchoolingRepository(conn);rows=repo.list_families(actor.school_id,scopes=scopes,q=q,contact_status=contact_status,academic_year_id=academic_year_id,enrolled_only=enrolled_only,limit=1000,offset=0)
        year=repo.active_year(actor.school_id) if academic_year_id is None else conn.execute(text('SELECT label FROM academic_years WHERE school_id=:sid AND id=:id'),{'sid':actor.school_id,'id':academic_year_id}).mappings().first()
        filters=[f"Année : {(year or {}).get('label','Année sélectionnée')}",'Inscrits dans l’année consultée' if enrolled_only else 'Répertoire global']
        if contact_status:filters.append('Contacts à compléter' if contact_status=='TO_COMPLETE' else 'Contacts complets')
        if q:filters.append(f'Recherche : {q}')
        data=family_directory_pdf(school=_school_identity(conn,actor.school_id),rows=rows,filters=filters)
        archive_generated(conn,actor,data=data,fmt='PDF',required_capability='families.directory.export',document_code='families.directory',title='Répertoire des familles',file_name='repertoire_familles.pdf',academic_year_id=academic_year_id if 'families.directory'!='students.profile' else None)
    return StreamingResponse(BytesIO(data),media_type='application/pdf',headers={'Content-Disposition':'inline; filename="repertoire_familles.pdf"'})

@router.get('/exports/families.xlsx')
def export_families_xlsx(q:str|None=None,academic_year_id:UUID|None=None,enrolled_only:bool=True,contact_status:Literal['COMPLETE','TO_COMPLETE']|None=None,actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
    _need(actor,'families.directory.export');scopes=_scopes(actor,'families.directory.export')
    with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as conn:
        repo=PostgresSchoolingRepository(conn);rows=repo.list_families(actor.school_id,scopes=scopes,q=q,contact_status=contact_status,academic_year_id=academic_year_id,enrolled_only=enrolled_only,limit=1000,offset=0)
        year=repo.active_year(actor.school_id) if academic_year_id is None else conn.execute(text('SELECT label FROM academic_years WHERE school_id=:sid AND id=:id'),{'sid':actor.school_id,'id':academic_year_id}).mappings().first()
        filters=[f"Année : {(year or {}).get('label','Année sélectionnée')}",'Inscrits dans l’année consultée' if enrolled_only else 'Répertoire global']
        if contact_status:filters.append('Contacts à compléter' if contact_status=='TO_COMPLETE' else 'Contacts complets')
        if q:filters.append(f'Recherche : {q}')
        data=family_directory_xlsx(school=_school_identity(conn,actor.school_id),rows=rows,filters=filters)
        archive_generated(conn,actor,data=data,fmt='XLSX',required_capability='families.directory.export',document_code='families.directory',title='Répertoire des familles',file_name='repertoire_familles.xlsx',academic_year_id=academic_year_id if 'families.directory'!='students.profile' else None)
    return StreamingResponse(BytesIO(data),media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',headers={'Content-Disposition':'attachment; filename="repertoire_familles.xlsx"'})

@router.get('/students/{student_id}/profile.pdf')
def export_student_profile(student_id:UUID,actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
    _need(actor,'students.profile.print_pdf');scopes=_scopes(actor,'students.profile.print_pdf')
    with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as conn:
        student=PostgresSchoolingRepository(conn).get_student(actor.school_id,student_id,scopes=scopes)
        if not student:raise HTTPException(status_code=404,detail='Élève introuvable')
        data=student_profile_pdf(school=_school_identity(conn,actor.school_id),student=student)
        archive_generated(conn,actor,data=data,fmt='PDF',required_capability='students.profile.print_pdf',document_code='students.profile',title='Fiche élève',file_name=f'fiche_eleve_{student_id}.pdf',academic_year_id=None)
    return StreamingResponse(BytesIO(data),media_type='application/pdf',headers={'Content-Disposition':'inline; filename="fiche_eleve.pdf"'})


def _benefit_json(v:Any)->Any:
    from decimal import Decimal
    if isinstance(v,Decimal):return str(v)
    if isinstance(v,dict):return {str(k):_benefit_json(x) for k,x in v.items()}
    if isinstance(v,(list,tuple)):return [_benefit_json(x) for x in v]
    return _jsonable(v)

class StudentBenefitBody(BaseModel):
    kind:Literal['LARGE_FAMILY','STAFF_CHILD']
    reason:str=Field(min_length=3,max_length=700)

class StudentBenefitEndBody(BaseModel):
    reason:str=Field(min_length=3,max_length=700)

@router.post('/students/{student_id}/benefits')
def grant_student_benefit(student_id:UUID,body:StudentBenefitBody,idempotency_key:str|None=Header(None,alias='Idempotency-Key'),actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
    """Avantage (Famille nombreuse, Enfant d'agent) pour un élève DÉJÀ inscrit (propriétaire, 29/11/2026) : mêmes règles qu'à
    l'inscription ; seules les échéances pas encore payées reçoivent la remise."""
    from edusync.modules.schooling.application import benefits_after_enrollment as B
    _need(actor,'finance.decisions.create');scopes=_scopes(actor,'finance.decisions.create');key=_key(idempotency_key)
    try:
        def action(conn,request_actor):
            if not PostgresSchoolingRepository(conn).get_student(actor.school_id,student_id,scopes=scopes): raise LookupError('Élève introuvable dans votre périmètre')
            payload=_benefit_json(B.grant(conn,actor.school_id,student_id,body.kind,body.reason))
            _audit_outbox(conn,request_actor,action='STUDENT_BENEFIT_GRANTED',entity_type='Student',entity_id=student_id,new=payload,reason=body.reason);return 201,payload
        return _mutate(services=services,actor=actor,key=key,operation='SCHOOLING_GRANT_BENEFIT',payload={**body.model_dump(mode='json'),'id':str(student_id)},action=action).body
    except Exception as exc:_error(exc)

@router.post('/students/{student_id}/benefits/{kind}/end')
def end_student_benefit(student_id:UUID,kind:Literal['LARGE_FAMILY','STAFF_CHILD'],body:StudentBenefitEndBody,idempotency_key:str|None=Header(None,alias='Idempotency-Key'),actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
    """Retirer l'avantage : désactivé (jamais supprimé), les échéances pas encore payées reviennent au plein tarif."""
    from edusync.modules.schooling.application import benefits_after_enrollment as B
    _need(actor,'finance.decisions.create');scopes=_scopes(actor,'finance.decisions.create');key=_key(idempotency_key)
    try:
        def action(conn,request_actor):
            if not PostgresSchoolingRepository(conn).get_student(actor.school_id,student_id,scopes=scopes): raise LookupError('Élève introuvable dans votre périmètre')
            payload=_benefit_json(B.end(conn,actor.school_id,student_id,kind,body.reason))
            _audit_outbox(conn,request_actor,action='STUDENT_BENEFIT_ENDED',entity_type='Student',entity_id=student_id,new=payload,reason=body.reason);return 200,payload
        return _mutate(services=services,actor=actor,key=key,operation='SCHOOLING_END_BENEFIT',payload={**body.model_dump(mode='json'),'id':str(student_id),'kind':kind},action=action).body
    except Exception as exc:_error(exc)

@router.get('/students/{student_id}/benefits')
def student_benefits(student_id:UUID,actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
    """Avantage de l'élève pour l'année en cours, et les avantages que l'école a activés (fiche élève)."""
    _need(actor,'students.read');scopes=_scopes(actor,'students.read')
    with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as conn:
        if not PostgresSchoolingRepository(conn).get_student(actor.school_id,student_id,scopes=scopes): raise HTTPException(status_code=404,detail='Élève introuvable dans votre périmètre')
        items=[dict(r) for r in conn.execute(text("""SELECT b.kind,b.configured_percent,b.notes,b.updated_at FROM student_benefits b
            JOIN academic_years y ON y.id=b.academic_year_id AND y.status='ACTIVE' WHERE b.school_id=:s AND b.student_id=:st AND b.active ORDER BY b.kind"""),
            {'s':actor.school_id,'st':student_id}).mappings().all()]
        enabled=list(conn.execute(text("""SELECT p.benefit_type FROM school_benefit_policies p JOIN academic_years y ON y.id=p.academic_year_id AND y.status='ACTIVE'
            WHERE p.school_id=:s AND p.enabled AND p.benefit_type IN ('LARGE_FAMILY','STAFF_CHILD') ORDER BY 1"""),{'s':actor.school_id}).scalars().all())
    return _benefit_json({'items':items,'enabled':enabled})
