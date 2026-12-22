from __future__ import annotations
from uuid import UUID
from fastapi import APIRouter,Depends,HTTPException
from pydantic import BaseModel,Field
from edusync.adapters.postgres_notifications import PostgresNotificationsDesk
from edusync.bootstrap.dependencies import get_services,require_school_actor
from edusync.bootstrap.services import AppServices
from edusync.shared.application.context import ActorContext

router=APIRouter(tags=['Notifications internes'])
def need(a,c):
    try:a.require(c)
    except PermissionError as e:raise HTTPException(403,str(e)) from e

@router.get('')
def list_notifications(actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
    need(actor,'notifications.internal.read')
    with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as c:
        rows=PostgresNotificationsDesk(c).select_notifications({'sid':str(actor.school_id),'uid':str(actor.user_id)})
        return {'items':[dict(r._mapping) for r in rows]}

@router.post('/{notification_id}/dismiss')
def dismiss(notification_id:UUID,actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
    # Reading one's own notification is not an administrative dismissal. Anyone who may read the inbox may mark
    # their own item as read; the UPDATE remains restricted by both user_id and school_id.
    if not ({'notifications.internal.read','notifications.internal.dismiss'} & set(actor.permissions)):
        need(actor,'notifications.internal.read')
    with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as c:
        row=PostgresNotificationsDesk(c).update_notifications({'id':str(notification_id),'sid':str(actor.school_id),'uid':str(actor.user_id)})
        if row is None:raise HTTPException(404,'Notification introuvable')
        return dict(row._mapping)

class CreateNotification(BaseModel):
    user_id:UUID;title:str=Field(min_length=2,max_length=180);body:str=Field(min_length=2,max_length=2000);category:str=Field('GENERAL',min_length=2,max_length=64)
@router.post('',status_code=201)
def create_notification(b:CreateNotification,actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
    need(actor,'notifications.internal.create')
    with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as c:
        member=PostgresNotificationsDesk(c).select_school_memberships({'sid':str(actor.school_id),'uid':str(b.user_id)})
        if member is None:raise HTTPException(409,"Le destinataire n'est pas un membre actif de cette école")
        row=PostgresNotificationsDesk(c).insert_notifications({'sid':str(actor.school_id),'uid':str(b.user_id),'cat':b.category,'title':b.title,'body':b.body})
    from edusync.shared.infrastructure.realtime import publish_inbox_changed
    publish_inbox_changed(services.settings.redis_url,[(str(b.user_id),str(actor.school_id))])  # after commit: real-time bell
    return dict(row._mapping)
