from __future__ import annotations
from uuid import UUID
from fastapi import APIRouter,Depends,HTTPException
from pydantic import BaseModel,Field
from edusync.adapters.postgres_notifications import PostgresNotificationsDesk
from edusync.modules.notifications.application.commands import mark_read,notify_member
from edusync.modules.notifications.application.queries import my_inbox
from edusync.shared.application.errors import NotFound,Refused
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
        return {'items':my_inbox(PostgresNotificationsDesk(c),school_id=actor.school_id,user_id=actor.user_id)}

@router.post('/{notification_id}/dismiss')
def dismiss(notification_id:UUID,actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
    # Reading one's own notification is not an administrative dismissal. Anyone who may read the inbox may mark
    # their own item as read; the UPDATE remains restricted by both user_id and school_id.
    if not ({'notifications.internal.read','notifications.internal.dismiss'} & set(actor.permissions)):
        need(actor,'notifications.internal.read')
    with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as c:
        try:return mark_read(PostgresNotificationsDesk(c),notification_id=notification_id,school_id=actor.school_id,user_id=actor.user_id)
        except NotFound as e:raise HTTPException(404,str(e)) from e

class CreateNotification(BaseModel):
    user_id:UUID;title:str=Field(min_length=2,max_length=180);body:str=Field(min_length=2,max_length=2000);category:str=Field('GENERAL',min_length=2,max_length=64)
@router.post('',status_code=201)
def create_notification(b:CreateNotification,actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
    need(actor,'notifications.internal.create')
    with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as c:
        try:row=notify_member(PostgresNotificationsDesk(c),school_id=actor.school_id,user_id=b.user_id,category=b.category,title=b.title,body=b.body)
        except Refused as e:raise HTTPException(e.status,str(e)) from e
    from edusync.shared.infrastructure.realtime import publish_inbox_changed
    publish_inbox_changed(services.settings.redis_url,[(str(b.user_id),str(actor.school_id))])  # after commit: real-time bell
    return row
