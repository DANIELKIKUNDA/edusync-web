"""Reading the school's audit journal."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any, Protocol, Sequence
from uuid import UUID

from edusync.modules.audit.domain.history import Reach


@dataclass(frozen=True, slots=True)
class JournalFilter:
    action: str | None = None
    entity_type: str | None = None
    entity_types: Sequence[str] = ()       # a domain of the journal screen (finances, schooling…) is several entity types at once
    actor_user_id: UUID | None = None
    date_from: datetime | None = None
    date_to: datetime | None = None


class JournalReader(Protocol):
    def events(self, school_id: UUID, wanted: JournalFilter, *, after: tuple[datetime, UUID] | None, limit: int) -> list[dict[str, Any]]:
        """Newest first, after this position."""

    def within(self, school_id: UUID, reach: Reach, entity_id: UUID) -> bool:
        """Does the record belong to these sections or classes?"""

    def history(self, school_id: UUID, entity_type: str, entity_id: UUID) -> list[dict[str, Any]]: ...
