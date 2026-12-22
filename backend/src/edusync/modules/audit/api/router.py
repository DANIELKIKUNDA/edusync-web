from __future__ import annotations
from datetime import datetime
from uuid import UUID
from fastapi import APIRouter,Depends,HTTPException,Query
from edusync.adapters.postgres_audit_reads import PostgresAuditReadDesk
from edusync.modules.audit.application import queries
from edusync.shared.application.errors import NotFound,Refused
from edusync.bootstrap.dependencies import get_services,require_school_actor
from edusync.bootstrap.services import AppServices
from edusync.shared.application.context import ActorContext

router=APIRouter(tags=['Audit transversal'])


def _actor_names(services:AppServices,school_id,items:list[dict])->list[dict]:
    """WHO acted (journal screen, 2026-10-28). The tenant role reads only its own users row (RLS users_tenant_self), so names
    come from the platform connection — strictly for members of THIS school and only the ids on the page."""
    ids=sorted({str(i['actor_user_id']) for i in items if i.get('actor_user_id')})
    names={}
    if ids:
        with services.platform_db.platform_transaction() as pc:
            names={str(r[0]):r[1] for r in PostgresAuditReadDesk(pc).select_users({'sid':str(school_id),'ids':ids})}
    return [{**i,'actor_name':names.get(str(i.get('actor_user_id')))} for i in items]
def need(a:ActorContext,c:str):
    try:a.require(c)
    except PermissionError as e:raise HTTPException(403,str(e)) from e

@router.get('/events')
def events(action:str|None=None,entity_type:str|None=None,entity_types:list[str]|None=Query(None,max_length=40),actor_user_id:UUID|None=None,date_from:datetime|None=None,date_to:datetime|None=None,limit:int=Query(100,ge=1,le=500),cursor_at:datetime|None=None,cursor_id:UUID|None=None,actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
    """Journal append-only paginé par keyset (occurred_at,id), stable à grande profondeur."""
    need(actor,'audit.school.read')
    if any(x is not None for x in (action,entity_type,entity_types,actor_user_id,date_from,date_to)): need(actor,'audit.school.filter')
    # actor_name (2026-10-28): the school journal screen shows WHO acted, not a bare identifier.
    try:
        with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as c:
            page=queries.journal(PostgresAuditReadDesk(c),school_id=actor.school_id,action=action,entity_type=entity_type,entity_types=entity_types,actor_user_id=actor_user_id,date_from=date_from,date_to=date_to,limit=limit,cursor_at=cursor_at,cursor_id=cursor_id)
    except Refused as e:raise HTTPException(e.status,str(e)) from e
    return {**page,'items':_actor_names(services,actor.school_id,page['items'])}

@router.get('/entities/{entity_type}/{entity_id}')
def entity_history(entity_type:str,entity_id:UUID,actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
    need(actor,'audit.entity.history.read')
    with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as c:
        try:items=queries.entity_history(c,actor,entity_type=entity_type,entity_id=entity_id)
        except NotFound as e:raise HTTPException(404,str(e)) from e
    return {'items':_actor_names(services,actor.school_id,items)}
