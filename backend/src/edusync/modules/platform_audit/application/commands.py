"""Write side of the platform audit log: an export is itself audited (once)."""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from edusync.modules.audit.domain.audit import AuditRecord
from edusync.modules.audit.ports.repositories import AuditRepository
from edusync.modules.platform_audit.domain import journal as rules
from edusync.modules.platform_audit.ports.journal import PlatformJournal
from edusync.shared.application.context import ActorContext


@dataclass(slots=True)
class ExportJournalHandler:
    journal: PlatformJournal
    audit: AuditRepository
    actor: ActorContext

    def export(self, filters: Mapping[str, Any]) -> Sequence[Sequence[Any]]:
        """The whole filtered set, bounded in period and rows, and the export recorded in the audit trail."""
        start = filters["dfrom"]
        rules.exportable_period(start, filters["dto"], datetime.now(start.tzinfo if start else None))
        rows = self.journal.export(filters, rules.EXPORT_MAX_ROWS + 1)
        rules.exportable_size(len(rows))
        self.audit.append(AuditRecord(action="PLATFORM_AUDIT_EXPORTED", entity_type="AuditLog", entity_id=None, actor_user_id=self.actor.user_id, school_id=None,
                                      source=self.actor.source, correlation_id=self.actor.correlation_id,
                                      new_data={"rows": len(rows), "filters": {k: (str(v) if v is not None else None) for k, v in filters.items()}}))
        return rows
