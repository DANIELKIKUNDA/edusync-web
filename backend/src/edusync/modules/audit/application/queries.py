"""Read side of the school's audit journal and of the history of one record."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any
from uuid import UUID

from edusync.modules.audit.domain.history import reach
from edusync.modules.audit.ports.journal import JournalFilter, JournalReader
from edusync.shared.application.context import ActorContext
from edusync.shared.application.errors import NotFound, Refused

HISTORY = 'audit.entity.history.read'


@dataclass(slots=True)
class JournalQueries:
    reader: JournalReader

    def page(self, school_id: UUID, wanted: JournalFilter, *, limit: int, cursor_at: datetime | None, cursor_id: UUID | None) -> dict[str, Any]:
        """Append-only journal, keyset page on (occurred_at,id), stable at any depth."""
        if (cursor_at is None) != (cursor_id is None):
            raise Refused('Le curseur doit contenir cursor_at et cursor_id', 422)
        found = self.reader.events(school_id, wanted, after=None if cursor_at is None else (cursor_at, cursor_id), limit=limit + 1)
        items, more = found[:limit], len(found) > limit
        return {'items': items, 'limit': limit, 'has_more': more,
                'next_cursor': {'occurred_at': items[-1]['occurred_at'], 'id': items[-1]['id']} if more and items else None}

    def entity_history(self, actor: ActorContext, entity_type: str, entity_id: UUID) -> list[dict[str, Any]]:
        """404 (existence not disclosed) unless the actor may read this record's domain and scope."""
        allowed = reach(entity_type, actor.permissions, actor.scopes_for(HISTORY))
        if allowed is None or not (allowed.whole_school or self.reader.within(actor.school_id, allowed, entity_id)):
            raise NotFound('Historique introuvable pour cet élément')
        return self.reader.history(actor.school_id, entity_type, entity_id)
