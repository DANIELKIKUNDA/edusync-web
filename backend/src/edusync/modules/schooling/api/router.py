from __future__ import annotations

from base64 import b64encode
from dataclasses import replace
from datetime import date, datetime, timezone
from io import BytesIO
from typing import Any, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy.exc import IntegrityError

from edusync.adapters.postgres_idempotency import PostgresIdempotencyRepository
from edusync.adapters.postgres_admissions import PostgresAdmissionDesk, PostgresBenefitDesk, PostgresEnrollmentDossiers, PostgresEnrollmentRows
from edusync.adapters.postgres_repositories import PostgresAuditRepository, PostgresOutboxRepository
from edusync.adapters.postgres_schooling import PostgresSchoolingRepository
from edusync.bootstrap.dependencies import get_services, require_school_actor
from edusync.bootstrap.services import AppServices
from edusync.modules.audit.domain.audit import AuditRecord
from edusync.adapters.postgres_school_identity import load_school_identity
from edusync.adapters.document_archive import archive_generated
from edusync.adapters.postgres_school_modules import PostgresSchoolModules
from edusync.modules.schooling.application.benefits import BenefitCommands, BenefitQueries
from edusync.adapters.documents.schooling import export_schooling_pdf_bytes, export_schooling_xlsx_bytes, family_directory_pdf, family_directory_xlsx, student_directory_pdf, student_directory_xlsx, student_profile_pdf
from edusync.modules.schooling.application.dossiers import DossierCommands, DossierQueries
from edusync.modules.schooling.application.enroll_family import EnrollFamily, EnrollFamilyHandler, admission_pack
from edusync.modules.schooling.application.family_scope import require_whole_family_scope as _require_whole_family_scope
from edusync.modules.schooling.application.registers import ENROLL_HEADERS, EnrollmentRegister, family_list_criteria, student_list_criteria
from edusync.modules.schooling.application.use_cases import SchoolingService
from edusync.modules.schooling.domain.departures import DEATH, DEATH_NOTE
from edusync.modules.schooling.domain.dossiers import approved_waivers, shown, without_payment_nor_waivers
from edusync.modules.schooling.domain.models import Guardian, GuardianRole
from edusync.modules.sync.domain.outbox import OutboxMessage
from edusync.shared.application.context import ActorContext
from edusync.shared.application.idempotency import IdempotentExecutor
from edusync.shared.domain.concurrency import IdempotencyConflict, IdempotencyInProgress, OptimisticConcurrencyError

router=APIRouter(tags=['Élèves, familles & inscriptions'])


def _need(actor:ActorContext, capability:str)->None:
    try: actor.require(capability)
    except PermissionError as exc: raise HTTPException(status_code=403,detail=str(exc)) from exc

def _need_one(actor:ActorContext, capabilities:tuple[str,...])->None:
    if not any(c in actor.permissions for c in capabilities):raise HTTPException(status_code=403,detail="Permission refusée")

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
        if not PostgresSchoolModules(conn).finance_active(actor.school_id):return {'items':[]}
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
    from edusync.adapters.documents.schooling import family_directory_rows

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
    _need_one(actor,('enrollments.create','enrollments.reenroll'))
    with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as conn:
        return _jsonable(BenefitQueries(PostgresBenefitDesk(conn,actor)).for_the_form(family_id))

class _DryRun(Exception):
    """Leaves the transaction (or the savepoint) with its answer: everything written is rolled back."""
    def __init__(self,result=None):super().__init__('preview');self.result=result

def _now_utc()->str:
    return datetime.utcnow().isoformat(timespec='seconds')+'Z'

def _enroll_capability(body:FamilyEnrollmentBody)->str:
    return 'enrollments.reenroll' if any(c.student_id for c in body.children) else 'enrollments.create'

def _enroll(conn,actor:ActorContext,body:FamilyEnrollmentBody,*,key:str,waivers:dict[int,dict]|None=None,settle:bool=True)->dict[str,Any]:
    service=SchoolingService(PostgresSchoolingRepository(conn),school_id=actor.school_id,actor_user_id=actor.user_id,permitted_scopes=_scopes(actor,_enroll_capability(body)))
    handler=EnrollFamilyHandler(service,PostgresAdmissionDesk(conn,actor),actor.user_id,may_waive='finance.decisions.create' in actor.permissions,may_collect='finance.checkout.collect' in actor.permissions,finance=PostgresSchoolModules(conn).finance_active(actor.school_id))
    return handler(EnrollFamily(form=body.model_dump(mode='python'),key=key,at=_now_utc(),waivers=waivers or {},settle=settle))

def _may(actor:ActorContext)->dict[str,bool]:
    return {'can_collect':'finance.checkout.collect' in actor.permissions,'can_waive':'finance.decisions.create' in actor.permissions}

def _dry_run(services:AppServices,actor:ActorContext,work):
    """Runs ``work(conn)`` for real, keeps its answer and rolls everything back."""
    try:
        with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as conn:raise _DryRun(work(conn))
    except _DryRun as answer:return _jsonable(answer.result)
    except Exception as exc:_error(exc)

@router.post('/enrollments/family/preview')
def preview_family_enrollment(body:FamilyEnrollmentBody,actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
    """Dry run of the atomic enrollment: same validations, same charges, same conditions — then everything is rolled
    back. The form shows, child by child with the class, what the school requires now and the family total."""
    _need(actor,_enroll_capability(body))
    def work(conn):
        out=_enroll(conn,actor,body,key='preview',settle=False)
        return {'conditions':out['conditions'],'waivers':out['waivers'],'count':out.get('count'),**_may(actor)}
    return _dry_run(services,actor,work)

@router.get('/enrollments/offline-admission')
def offline_admission(actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
    """Offline enrollment (owner, 2026-11-08: « l'inscription doit être faite offline, en attente »). For each class of the
    active year, what a NEW pupil must pay at enrollment — computed by the SAME dry run as the preview (charges generated,
    conditions, missing fees), then rolled back. The device keeps it to show the amounts without network; the server
    re-checks everything when the enrollment is replayed with its Idempotency-Key."""
    _need(actor,'enrollments.create')
    def work(conn):
        def conditions_of(class_id:UUID)->dict[str,Any]:
            body=FamilyEnrollmentBody(household_confidence='NONE',primary_guardian=GuardianInput(full_name='Copie hors connexion'),
                                      children=[ChildInput(last_name='HORS',middle_name='CONNEXION',first_name='Calcul',class_id=class_id,gender='F')])
            try:
                with conn.begin_nested():raise _DryRun(_enroll(conn,actor,body,key='offline-pack',settle=False)['conditions'])
            except _DryRun as answer:return answer.result
        desk=PostgresAdmissionDesk(conn,actor)
        return {'generated_at':datetime.now(timezone.utc).isoformat(),**admission_pack(desk.open_classes(),desk.policy(),conditions_of),'can_collect':_may(actor)['can_collect']}
    return _dry_run(services,actor,work)

@router.post('/enrollments/family',status_code=201)
def enroll_family(body:FamilyEnrollmentBody,response:Response,idempotency_key:str|None=Header(None,alias='Idempotency-Key'),actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
    _need(actor,_enroll_capability(body));key=_key(idempotency_key)
    try:
        def action(conn,request_actor):
            payload=_enroll(conn,request_actor,body,key=key)
            _audit_outbox(conn,request_actor,action='FAMILY_ENROLLMENT_COMPLETED',entity_type='Family',entity_id=UUID(payload['family_id']),new=payload);return 201,payload
        result=_mutate(services=services,actor=actor,key=key,operation='SCHOOLING_FAMILY_ENROLLMENT',payload=body.model_dump(mode='json'),action=action);response.status_code=result.status_code;return result.body
    except Exception as exc:_error(exc)

# ---------------------------------------------------------------- dossiers « en attente de paiement » (2026-11-06)
_DOSSIER_READERS=('enrollments.create','enrollments.reenroll','finance.checkout.collect','finance.decisions.create')

def _trail(conn,actor:ActorContext):
    def write(action:str,entity_type:str,entity_id:UUID,new:dict[str,Any],reason:str|None=None)->None:
        _audit_outbox(conn,actor,action=action,entity_type=entity_type,entity_id=entity_id,new=new,reason=reason)
    return write

def _dossiers(conn,actor:ActorContext)->DossierCommands:
    return DossierCommands(PostgresEnrollmentDossiers(conn,actor),_trail(conn,actor))

def _on_dossier(services:AppServices,actor:ActorContext,work):
    try:
        with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as conn:
            return _jsonable(work(_dossiers(conn,replace(actor,correlation_id=uuid4()))))
    except Exception as exc:_error(exc)

@router.post('/enrollment-dossiers',status_code=201)
def create_enrollment_dossier(body:FamilyEnrollmentBody,idempotency_key:str|None=Header(None,alias='Idempotency-Key'),actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
    """The form is kept without enrolling anybody; it is validated now (dry run) so the cashier only has to collect."""
    _need(actor,_enroll_capability(body));form=body.model_dump(mode='json')
    kept,_=without_payment_nor_waivers(form,actor.user_id)
    def check(conn):_enroll(conn,actor,FamilyEnrollmentBody.model_validate(kept),key='dossier',settle=False)
    _dry_run(services,actor,check)
    # Offline (owner, 2026-11-08): a dossier recorded without network is replayed with its Idempotency-Key — the same
    # key gives the same dossier, never a second one.
    if not idempotency_key:return _on_dossier(services,actor,lambda dossiers:dossiers.create(form,actor.user_id))
    try:
        return _mutate(services=services,actor=actor,key=_key(idempotency_key),operation='SCHOOLING_ENROLLMENT_DOSSIER',payload=form,
                       action=lambda conn,request_actor:(201,_jsonable(_dossiers(conn,request_actor).create(form,actor.user_id)))).body
    except Exception as exc:_error(exc)

@router.get('/enrollment-dossiers')
def list_enrollment_dossiers(status:Literal['PENDING','COMPLETED','CANCELLED']='PENDING',actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
    _need_one(actor,_DOSSIER_READERS)
    with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as conn:
        return {"items":_jsonable(DossierQueries(PostgresEnrollmentDossiers(conn,actor)).listed(status))}

@router.get('/enrollment-dossiers/{dossier_id}/preview')
def preview_enrollment_dossier(dossier_id:UUID,actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
    _need_one(actor,_DOSSIER_READERS)
    def work(conn):
        dossier=DossierQueries(PostgresEnrollmentDossiers(conn,actor)).get(dossier_id)
        out=_enroll(conn,actor,FamilyEnrollmentBody.model_validate(dossier['payload']),key='preview',waivers=approved_waivers(dossier),settle=False)
        return {'dossier':shown(dossier),'conditions':out['conditions'],**_may(actor)}
    return _dry_run(services,actor,work)

class DossierWaiver(BaseModel):
    index:int=Field(ge=0,le=19)
    reason:str|None=Field(default=None,min_length=5,max_length=300)   # None removes the waiver
    expected_version:int=Field(ge=1)

@router.post('/enrollment-dossiers/{dossier_id}/waivers')
def set_dossier_waiver(dossier_id:UUID,body:DossierWaiver,actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
    _need(actor,'finance.decisions.create')
    return _on_dossier(services,actor,lambda dossiers:dossiers.decide_waiver(dossier_id,body.expected_version,body.index,body.reason,actor.user_id,_now_utc()))

class DossierComplete(BaseModel):
    payment:AdmissionPayment|None=None
    expected_version:int=Field(ge=1)

@router.post('/enrollment-dossiers/{dossier_id}/complete',status_code=201)
def complete_enrollment_dossier(dossier_id:UUID,body:DossierComplete,response:Response,idempotency_key:str|None=Header(None,alias='Idempotency-Key'),actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
    """Cashier: collect the conditions and enroll the dossier's children in ONE transaction (all or nothing)."""
    key=_key(idempotency_key)
    def action(conn,request_actor):
        def enroll(form,waivers):
            enrollment=FamilyEnrollmentBody.model_validate({**form,'payment':body.payment.model_dump() if body.payment else None})
            _need(actor,_enroll_capability(enrollment))
            return _enroll(conn,request_actor,enrollment,key=key,waivers=waivers)
        return 201,_dossiers(conn,request_actor).complete(dossier_id,body.expected_version,enroll)
    try:
        result=_mutate(services=services,actor=actor,key=key,operation='SCHOOLING_DOSSIER_COMPLETION',payload={'dossier':str(dossier_id),**body.model_dump(mode='json')},action=action)
        response.status_code=result.status_code;return result.body
    except Exception as exc:_error(exc)

class DossierCancel(BaseModel):
    reason:str=Field(min_length=3,max_length=300)
    expected_version:int=Field(ge=1)

@router.post('/enrollment-dossiers/{dossier_id}/cancel')
def cancel_enrollment_dossier(dossier_id:UUID,body:DossierCancel,actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
    _need_one(actor,('enrollments.create','enrollments.reenroll','finance.checkout.collect'))
    return _on_dossier(services,actor,lambda dossiers:dossiers.cancel(dossier_id,body.expected_version,body.reason))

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

class DeathBody(BaseModel):
    effective_date:date=Field(default_factory=date.today)

@router.post('/students/{student_id}/death')
def death(student_id:UUID,body:DeathBody,if_match:str|None=Header(None,alias='If-Match'),idempotency_key:str|None=Header(None,alias='Idempotency-Key'),actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
    """Apart from the dropouts (owner, 2026-12-27). The same right as a dropout; only the day is asked."""
    return _lifecycle('students.lifecycle.abandon',DEATH,student_id,LifecycleBody(effective_date=body.effective_date,reason=DEATH_NOTE),if_match,idempotency_key,actor,services)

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
            from edusync.adapters.postgres_school_alerts import school_alerts
            school_alerts(conn).student_left(actor.school_id,student_id,event=event,reason=body.reason,by=actor.user_id);return 200,payload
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
    return load_school_identity(conn,school_id)

def _printed_identity(school:dict[str,Any])->dict[str,Any]:
    # Offline lists are drawn in the browser (owner, 2026-12-08): same letterhead text as the server PDFs, no storage key.
    return {k:school.get(k) for k in ('name','address','city','province','phone','email','motto')}

def _year_label(repo:PostgresSchoolingRepository,school_id:UUID,academic_year_id:UUID|None)->str|None:
    year=repo.active_year(school_id) if academic_year_id is None else repo.year(school_id,academic_year_id)
    return (year or {}).get('label')

STUDENT_KIND_FR={'NEW':'Nouvelles inscriptions','REENROLLMENT':'Réinscriptions','STAFF_CHILD':'Enfants d’agents','MOVED':'Départs','TO_COMPLETE':'Dossiers à compléter'}

@router.get('/exports/students.pdf')
def export_students_pdf(q:str|None=None,academic_year_id:UUID|None=None,section_id:UUID|None=None,class_id:UUID|None=None,status:str|None=None,gender:Literal['M','F']|None=None,all_years:bool=False,option_id:UUID|None=None,kind:Literal['NEW','REENROLLMENT','STAFF_CHILD','MOVED','TO_COMPLETE']|None=None,actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
    _need(actor,'students.directory.export');scopes=_scopes(actor,'students.directory.export')
    with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as conn:
        repo=PostgresSchoolingRepository(conn);rows=repo.list_students(actor.school_id,scopes=scopes,q=q,class_id=class_id,section_id=section_id,academic_year_id=academic_year_id,gender=gender,status=status,all_years=all_years,option_id=option_id,kind=kind,limit=1000,offset=0)
        filters=student_list_criteria(None if all_years else _year_label(repo,actor.school_id,academic_year_id),all_years=all_years,section_id=section_id,class_id=class_id,
                                      option_id=option_id,status=status,gender=gender,kind_label=STUDENT_KIND_FR[kind] if kind else None,q=q)
        data=student_directory_pdf(school=_school_identity(conn,actor.school_id),rows=rows,filters=filters)
        archive_generated(conn,actor,data=data,fmt='PDF',required_capability='students.directory.export',document_code='students.directory',title='Annuaire des élèves',file_name='annuaire_eleves.pdf',academic_year_id=academic_year_id if 'students.directory'!='students.profile' else None)
    return StreamingResponse(BytesIO(data),media_type='application/pdf',headers={'Content-Disposition':'inline; filename="annuaire_eleves.pdf"'})

@router.get('/exports/students.xlsx')
def export_students_xlsx(q:str|None=None,academic_year_id:UUID|None=None,section_id:UUID|None=None,class_id:UUID|None=None,status:str|None=None,gender:Literal['M','F']|None=None,all_years:bool=False,option_id:UUID|None=None,kind:Literal['NEW','REENROLLMENT','STAFF_CHILD','MOVED','TO_COMPLETE']|None=None,actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
    _need(actor,'students.directory.export');scopes=_scopes(actor,'students.directory.export')
    with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as conn:
        repo=PostgresSchoolingRepository(conn);rows=repo.list_students(actor.school_id,scopes=scopes,q=q,class_id=class_id,section_id=section_id,academic_year_id=academic_year_id,gender=gender,status=status,all_years=all_years,option_id=option_id,kind=kind,limit=1000,offset=0)
        filters=student_list_criteria(None if all_years else _year_label(repo,actor.school_id,academic_year_id),all_years=all_years,section_id=section_id,class_id=class_id,
                                      option_id=option_id,status=status,gender=gender,kind_label=STUDENT_KIND_FR[kind] if kind else None,q=q)
        data=student_directory_xlsx(school=_school_identity(conn,actor.school_id),rows=rows,filters=filters)
        archive_generated(conn,actor,data=data,fmt='XLSX',required_capability='students.directory.export',document_code='students.directory',title='Annuaire des élèves',file_name='annuaire_eleves.xlsx',academic_year_id=academic_year_id if 'students.directory'!='students.profile' else None)
    return StreamingResponse(BytesIO(data),media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',headers={'Content-Disposition':'attachment; filename="annuaire_eleves.xlsx"'})

# Register of enrollments (owner decision 2026-10-30): one business capability for PDF / Excel / print (aliases), the
# section scope applied IN the SQL query, archived like every official export. Read only.
def _enrollment_register(conn,actor:ActorContext)->EnrollmentRegister:
    try:return EnrollmentRegister.within(PostgresEnrollmentRows(conn,actor),_scopes(actor,'enrollments.export'))
    except PermissionError as exc:_error(exc)


@router.get('/enrollment-register/offline-copy')
def offline_enrollment_register(academic_year_id: UUID | None = None, section_id: UUID | None = None,
                                class_id: UUID | None = None, actor: ActorContext = Depends(require_school_actor),
                                services: AppServices = Depends(get_services)):
    _need(actor, 'enrollments.export')
    with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as conn:
        rows = _enrollment_register(conn, actor).for_the_device(academic_year_id, section_id, class_id)
        identity = _school_identity(conn, actor.school_id)
        return {'items': rows, 'school_name': identity.get('name'), 'school': _printed_identity(identity)}


@router.get('/exports/enrollments.pdf')
def export_enrollments_pdf(academic_year_id:UUID|None=None,section_id:UUID|None=None,class_id:UUID|None=None,status:Literal['DRAFT','VALIDATED','CANCELLED','COMPLETED']|None=None,actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
    _need(actor,'enrollments.export')
    with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as conn:
        filters,table=_enrollment_register(conn,actor).printed(academic_year_id,section_id,class_id,status)
        data=export_schooling_pdf_bytes(school=_school_identity(conn,actor.school_id),title='Registre des inscriptions',filters=filters,headers=ENROLL_HEADERS,rows=table)
        archive_generated(conn,actor,data=data,fmt='PDF',required_capability='enrollments.export',document_code='enrollments.register',title='Registre des inscriptions',file_name='registre_inscriptions.pdf',academic_year_id=academic_year_id)
    return StreamingResponse(BytesIO(data),media_type='application/pdf',headers={'Content-Disposition':'inline; filename="registre_inscriptions.pdf"'})

@router.get('/exports/enrollments.xlsx')
def export_enrollments_xlsx(academic_year_id:UUID|None=None,section_id:UUID|None=None,class_id:UUID|None=None,status:Literal['DRAFT','VALIDATED','CANCELLED','COMPLETED']|None=None,actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
    _need(actor,'enrollments.export')
    with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as conn:
        filters,table=_enrollment_register(conn,actor).printed(academic_year_id,section_id,class_id,status)
        data=export_schooling_xlsx_bytes(school=_school_identity(conn,actor.school_id),title='Registre des inscriptions',filters=filters,headers=ENROLL_HEADERS,rows=table)
        archive_generated(conn,actor,data=data,fmt='XLSX',required_capability='enrollments.export',document_code='enrollments.register',title='Registre des inscriptions',file_name='registre_inscriptions.xlsx',academic_year_id=academic_year_id)
    return StreamingResponse(BytesIO(data),media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',headers={'Content-Disposition':'attachment; filename="registre_inscriptions.xlsx"'})

@router.get('/exports/families.pdf')
def export_families_pdf(q:str|None=None,academic_year_id:UUID|None=None,enrolled_only:bool=True,contact_status:Literal['COMPLETE','TO_COMPLETE']|None=None,actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
    _need(actor,'families.directory.export');scopes=_scopes(actor,'families.directory.export')
    with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as conn:
        repo=PostgresSchoolingRepository(conn);rows=repo.list_families(actor.school_id,scopes=scopes,q=q,contact_status=contact_status,academic_year_id=academic_year_id,enrolled_only=enrolled_only,limit=1000,offset=0)
        filters=family_list_criteria(_year_label(repo,actor.school_id,academic_year_id),enrolled_only=enrolled_only,contact_status=contact_status,q=q)
        data=family_directory_pdf(school=_school_identity(conn,actor.school_id),rows=rows,filters=filters)
        archive_generated(conn,actor,data=data,fmt='PDF',required_capability='families.directory.export',document_code='families.directory',title='Répertoire des familles',file_name='repertoire_familles.pdf',academic_year_id=academic_year_id if 'families.directory'!='students.profile' else None)
    return StreamingResponse(BytesIO(data),media_type='application/pdf',headers={'Content-Disposition':'inline; filename="repertoire_familles.pdf"'})

@router.get('/exports/families.xlsx')
def export_families_xlsx(q:str|None=None,academic_year_id:UUID|None=None,enrolled_only:bool=True,contact_status:Literal['COMPLETE','TO_COMPLETE']|None=None,actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
    _need(actor,'families.directory.export');scopes=_scopes(actor,'families.directory.export')
    with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as conn:
        repo=PostgresSchoolingRepository(conn);rows=repo.list_families(actor.school_id,scopes=scopes,q=q,contact_status=contact_status,academic_year_id=academic_year_id,enrolled_only=enrolled_only,limit=1000,offset=0)
        filters=family_list_criteria(_year_label(repo,actor.school_id,academic_year_id),enrolled_only=enrolled_only,contact_status=contact_status,q=q)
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
    _need(actor,'finance.decisions.create');scopes=_scopes(actor,'finance.decisions.create');key=_key(idempotency_key)
    try:
        def action(conn,request_actor):
            if not PostgresSchoolingRepository(conn).get_student(actor.school_id,student_id,scopes=scopes): raise LookupError('Élève introuvable dans votre périmètre')
            payload=_benefit_json(BenefitCommands(PostgresBenefitDesk(conn,actor)).grant(student_id,body.kind,body.reason))
            _audit_outbox(conn,request_actor,action='STUDENT_BENEFIT_GRANTED',entity_type='Student',entity_id=student_id,new=payload,reason=body.reason);return 201,payload
        return _mutate(services=services,actor=actor,key=key,operation='SCHOOLING_GRANT_BENEFIT',payload={**body.model_dump(mode='json'),'id':str(student_id)},action=action).body
    except Exception as exc:_error(exc)

@router.post('/students/{student_id}/benefits/{kind}/end')
def end_student_benefit(student_id:UUID,kind:Literal['LARGE_FAMILY','STAFF_CHILD'],body:StudentBenefitEndBody,idempotency_key:str|None=Header(None,alias='Idempotency-Key'),actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
    """Retirer l'avantage : désactivé (jamais supprimé), les échéances pas encore payées reviennent au plein tarif."""
    _need(actor,'finance.decisions.create');scopes=_scopes(actor,'finance.decisions.create');key=_key(idempotency_key)
    try:
        def action(conn,request_actor):
            if not PostgresSchoolingRepository(conn).get_student(actor.school_id,student_id,scopes=scopes): raise LookupError('Élève introuvable dans votre périmètre')
            payload=_benefit_json(BenefitCommands(PostgresBenefitDesk(conn,actor)).end(student_id,kind,body.reason))
            _audit_outbox(conn,request_actor,action='STUDENT_BENEFIT_ENDED',entity_type='Student',entity_id=student_id,new=payload,reason=body.reason);return 200,payload
        return _mutate(services=services,actor=actor,key=key,operation='SCHOOLING_END_BENEFIT',payload={**body.model_dump(mode='json'),'id':str(student_id),'kind':kind},action=action).body
    except Exception as exc:_error(exc)

@router.get('/students/{student_id}/benefits')
def student_benefits(student_id:UUID,actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
    """Avantage de l'élève pour l'année en cours, et les avantages que l'école a activés (fiche élève)."""
    _need(actor,'students.read');scopes=_scopes(actor,'students.read')
    with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as conn:
        if not PostgresSchoolingRepository(conn).get_student(actor.school_id,student_id,scopes=scopes): raise HTTPException(status_code=404,detail='Élève introuvable dans votre périmètre')
        return _benefit_json(BenefitQueries(PostgresBenefitDesk(conn,actor)).of_student(student_id))
