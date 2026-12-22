"""Read side of the internal notifications."""
from __future__ import annotations

from uuid import UUID

from edusync.modules.notifications.ports.inbox import Inbox


def my_inbox(inbox: Inbox, *, school_id: UUID, user_id: UUID) -> list[dict]:
    """The actor's own notifications in this school."""
    return [dict(r._mapping) for r in inbox.select_notifications({"sid": str(school_id), "uid": str(user_id)})]
