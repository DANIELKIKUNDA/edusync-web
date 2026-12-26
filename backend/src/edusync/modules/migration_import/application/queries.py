"""What the import screens show of the batches."""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from uuid import UUID

from edusync.modules.migration_import.ports.imports import BatchBook, Row, Suggestions
from edusync.shared.application.errors import NotFound


@dataclass(slots=True)
class ImportQueries:
    book: BatchBook
    suggestions: Suggestions

    def recent_students(self, school_id: UUID, limit: int) -> dict[str, Any]:
        return {"items": [{k: str(v) if isinstance(v, (UUID, datetime)) else v for k, v in r.items()} for r in self.book.recent_students(school_id, limit)]}

    def history(self, school_id: UUID, kind: str, limit: int, offset: int) -> tuple[int, Sequence[Row]]:
        return self.book.history(kind, school_id, limit, offset)

    def report(self, school_id: UUID, kind: str, batch_id: UUID) -> tuple[Row | None, Sequence[Row]]:
        return self.book.report(kind, school_id, batch_id)

    def past_payment_suggestions(self, school_id: UUID, row_id: UUID) -> dict[str, Any]:
        n = self.book.history_line(school_id, row_id)
        if n is None:
            raise NotFound("Ligne d'import historique introuvable")
        return {"row_id": str(row_id), "matricule": n.get("matricule"),
                "suggestions": self.suggestions.history_suggestions(school_id, matricule=n.get("matricule") or "", year_label=n.get("year"))}
