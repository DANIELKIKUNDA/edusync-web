from __future__ import annotations
from datetime import datetime
from fastapi import APIRouter,Depends,HTTPException,Query
from pydantic import BaseModel,Field
from uuid import UUID
from edusync.adapters.postgres_sync import PostgresSyncDesk
from edusync.bootstrap.dependencies import get_services,require_school_actor
from edusync.bootstrap.services import AppServices
from edusync.shared.application.context import ActorContext
from edusync.shared.application.errors import NotFound,Refused
from edusync.adapters.postgres_repositories import PostgresAuditRepository
from edusync.modules.sync.application import commands,queries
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
        return queries.status(PostgresSyncDesk(c),school_id=actor.school_id)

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
    with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as c:commands.revoke_device(PostgresSyncDesk(c),school_id=actor.school_id,device_id=device_id)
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
