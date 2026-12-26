"""Read side of the platform audit log (append-only: this module only reads)."""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from edusync.modules.platform_audit.domain import journal as rules
from edusync.modules.platform_audit.ports.journal import PlatformJournal
from edusync.shared.application.errors import NotFound, Refused


@dataclass(slots=True)
class PlatformJournalQueries:
    journal: PlatformJournal

    def page(self, filters: Mapping[str, Any], *, limit: int, cursor_at: str | None, cursor_id: UUID | None, sort: str) -> dict[str, Any]:
        """One page, keyset on (occurred_at, id), newest first by default; one query for the page."""
        if (cursor_at is None) != (cursor_id is None):
            raise Refused("Curseur incomplet", 422)
        if sort not in rules.SORTS:
            raise Refused("Tri invalide", 422)
        found = self.journal.page(filters, newest_first=sort == "newest", after=(rules.moment(cursor_at), cursor_id) if cursor_id else None, limit=limit + 1)
        items, more = found[:limit], len(found) > limit
        return {"items": items, "has_more": more, "actions": self.journal.known_actions(),
                "next_cursor": {"at": items[-1]["occurred_at"].isoformat(), "id": str(items[-1]["id"])} if more and items else None}

    def event(self, event_id: UUID) -> dict[str, Any]:
        """One event, the events of the same correlation, what still exists of its school / author / object; secrets masked."""
        found = self.journal.event(event_id)
        if not found:
            raise NotFound("Événement introuvable")
        related = self.journal.same_correlation(found["correlation_id"], except_id=event_id) if found["correlation_id"] else []
        shown = {k: v for k, v in found.items() if k != "idempotency_key"}      # internal replay key: not useful to a reader
        return {**shown, "related": related, "context": self.journal.still_exists(found),
                "old_json": rules.redact(found["old_json"]), "new_json": rules.redact(found["new_json"])}
