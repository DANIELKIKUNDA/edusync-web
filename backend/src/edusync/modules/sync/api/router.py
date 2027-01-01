from __future__ import annotations
from datetime import datetime,timezone
from fastapi import APIRouter,Depends,HTTPException,Query
from pydantic import BaseModel,Field
from uuid import UUID
from edusync.adapters.postgres_sync import PlatformMemberNames,PostgresSyncDesk,SchoolDeviceAlerts
from edusync.bootstrap.dependencies import get_services,require_school_actor
from edusync.bootstrap.services import AppServices
from edusync.shared.application.context import ActorContext
from edusync.shared.application.errors import NotFound,Refused
from edusync.adapters.postgres_repositories import PostgresAuditRepository
from edusync.adapters.postgres_access_policies import PostgresRolePolicyBook
from edusync.modules.sync.domain.device_reports import InvalidDeviceReport,build_report
from edusync.modules.sync.application import commands,queries
from edusync.shared.infrastructure.school_time import school_now
router=APIRouter(tags=['Synchronisation'])
def need(a,c):
    try:a.require(c)
    except PermissionError as e:raise HTTPException(403,str(e)) from e
def refused(e):
    return HTTPException(404 if isinstance(e,NotFound) else e.status,str(e))
@router.get('/status')
def status(actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
    need(actor,'sync.status.read')
    with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as c:
        return queries.status(PostgresSyncDesk(c),school_id=actor.school_id,now=datetime.now(timezone.utc),holders=PostgresRolePolicyBook(c))

class DeviceInput(BaseModel): label:str=Field(min_length=2,max_length=160);platform:str=Field(default='WEB',max_length=40)
@router.get('/devices')
def devices(actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
    need(actor,'sync.status.read')
    with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as c:return {'items':queries.devices(PostgresSyncDesk(c),school_id=actor.school_id)}
@router.post('/devices',status_code=201)
def register_device(b:DeviceInput,actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
    need(actor,'sync.device.register')
    with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as c:return commands.register_device(PostgresSyncDesk(c),actor=actor,label=b.label,platform=b.platform)
@router.post('/devices/{device_id}/revoke',status_code=204)
def revoke_device(device_id:UUID,actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
    need(actor,'sync.device.revoke')
    with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as c:commands.revoke_device(PostgresSyncDesk(c),school_id=actor.school_id,device_id=device_id,audit=PostgresAuditRepository(c),actor=actor)
@router.get('/conflicts')
def conflicts(limit:int=Query(100,ge=1,le=300),cursor_at:datetime|None=None,cursor_id:UUID|None=None,actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
    need(actor,'sync.conflicts.read')
    with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as c:
      try:return queries.conflicts(PostgresSyncDesk(c),school_id=actor.school_id,limit=limit,cursor_at=cursor_at,cursor_id=cursor_id)
      except Refused as e:raise refused(e) from e

@router.get('/outbox/pending')
def pending_outbox(limit:int=Query(100,ge=1,le=300),cursor_at:datetime|None=None,cursor_id:UUID|None=None,actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
    need(actor,'sync.status.read')
    with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as c:
      try:return queries.pending_outbox(PostgresSyncDesk(c),school_id=actor.school_id,limit=limit,cursor_at=cursor_at,cursor_id=cursor_id)
      except Refused as e:raise refused(e) from e


class ConflictResolutionInput(BaseModel):
    decision:str=Field(pattern="^(RESOLVED|DISMISSED)$")
    note:str=Field(min_length=5,max_length=1000)

@router.get('/review-conflicts')
def review_conflicts(limit:int=Query(100,ge=1,le=300),actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
    need(actor,'sync.conflicts.read')
    with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as c:
        return {'items':queries.review_conflicts(PostgresSyncDesk(c),school_id=actor.school_id,limit=limit)}

@router.post('/review-conflicts/{conflict_id}/resolve')
def resolve_conflict(conflict_id:UUID,b:ConflictResolutionInput,actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
    need(actor,'sync.conflicts.resolve')
    with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as c:
        try:return commands.resolve_conflict(PostgresSyncDesk(c),PostgresAuditRepository(c),actor=actor,conflict_id=conflict_id,decision=b.decision,note=b.note)
        except (NotFound,Refused) as e:raise refused(e) from e


# What each copy of the app keeps without network (owner, 31/12/2026, robot hors connexion).
class RefusalInput(BaseModel):
    operation_key:str=Field(min_length=1,max_length=180);label:str=Field(min_length=1,max_length=400)
    reason:str|None=Field(default=None,max_length=1000);made_at:datetime|None=None
class InstallationReportInput(BaseModel):
    label:str=Field(min_length=1,max_length=400);pending:int=Field(ge=0);oldest_pending_at:datetime|None=None
    last_sync_at:datetime|None=None;device_id:UUID|None=None;refusals:list[RefusalInput]=Field(default_factory=list,max_length=500)

@router.post('/installations/{installation_id}/report')
def report_installation(installation_id:UUID,b:InstallationReportInput,actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
    """Every school member works offline (owner, 2026-10-31), so every member reports HIS OWN queue: no capability is
    required, the user and the school come from the session, and nothing but the caller's own snapshot is written."""
    try:report=build_report(installation_id=installation_id,label=b.label,pending=b.pending,oldest_pending_at=b.oldest_pending_at,
        last_sync_at=b.last_sync_at,refusals=[r.model_dump() for r in b.refusals],device_id=b.device_id,now=datetime.now(timezone.utc))
    except InvalidDeviceReport as e:raise HTTPException(422,str(e)) from e
    with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as c:
        return commands.report_device(PostgresSyncDesk(c),actor=actor,report=report,alerts=SchoolDeviceAlerts(c,services))

class AskAuthorizationInput(BaseModel):
    label:str=Field(default='',max_length=80)

@router.post('/installations/{installation_id}/ask-authorization')
def ask_authorization(installation_id:UUID,b:AskAuthorizationInput,actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
    """From the member's own device (01/01/2027): « demander l'autorisation » to whoever may authorize devices. No capability
    beyond collecting cash offline (checked by the command); the user and the school come from the session."""
    with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as c:
        try:return commands.ask_device_authorization(PostgresSyncDesk(c),SchoolDeviceAlerts(c,services),actor=actor,installation_id=installation_id,
                                                     label=b.label,day=school_now().date().isoformat())
        except (NotFound,Refused) as e:raise refused(e) from e

@router.get('/installations')
def installations(actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
    need(actor,'sync.status.read')
    with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as c:
        return {'items':queries.installations(PostgresSyncDesk(c),school_id=actor.school_id,now=datetime.now(timezone.utc),names=PlatformMemberNames(services.platform_db))}

@router.get('/refusals')
def refusals(actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
    need(actor,'sync.conflicts.read')
    with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as c:
        return {'items':queries.refusals(PostgresSyncDesk(c),school_id=actor.school_id,names=PlatformMemberNames(services.platform_db))}

class AuthorizeInput(BaseModel): user_id:UUID

@router.post('/installations/{installation_id}/authorize')
def authorize_installation(installation_id:UUID,b:AuthorizeInput,actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
    """From the school's desk: the administrator or the manager authorizes the phone a member already uses (31/12/2026)."""
    need(actor,'sync.device.register')
    with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as c:
        try:return commands.authorize_installation(PostgresSyncDesk(c),PostgresAuditRepository(c),actor=actor,installation_id=installation_id,user_id=b.user_id)
        except (NotFound,Refused) as e:raise refused(e) from e
