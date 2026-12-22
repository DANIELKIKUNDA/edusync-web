"""Write side of the internal notifications."""
from __future__ import annotations

from uuid import UUID

from edusync.modules.notifications.ports.inbox import Inbox
from edusync.shared.application.errors import NotFound, Refused


def mark_read(inbox: Inbox, *, notification_id: UUID, school_id: UUID, user_id: UUID) -> dict:
    """Only one's own notification, in this school."""
    row = inbox.update_notifications({"id": str(notification_id), "sid": str(school_id), "uid": str(user_id)})
    if row is None:
        raise NotFound("Notification introuvable")
    return dict(row._mapping)


def notify_member(inbox: Inbox, *, school_id: UUID, user_id: UUID, category: str, title: str, body: str) -> dict:
    """A notification for an active member of this school only."""
    if inbox.select_school_memberships({"sid": str(school_id), "uid": str(user_id)}) is None:
        raise Refused("Le destinataire n'est pas un membre actif de cette école")
    row = inbox.insert_notifications({"sid": str(school_id), "uid": str(user_id), "cat": category, "title": title, "body": body})
    return dict(row._mapping)
