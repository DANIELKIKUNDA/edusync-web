"""The requests, as the platform reads them. Nothing here changes anything."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any
from uuid import UUID

from edusync.modules.school_openings.domain.opening import ACCEPTED, REFUSED, WAITING
from edusync.modules.school_openings.ports.openings import OpeningDirectory
from edusync.shared.domain.errors import RuleViolation


@dataclass(slots=True)
class OpeningQueries:
    directory: OpeningDirectory

    def list(self, reader: UUID, status: str = WAITING) -> dict[str, Any]:
        if status not in (WAITING, ACCEPTED, REFUSED):
            raise RuleViolation("Filtre inconnu.", 422)
        return {"items": [dict(r) for r in self.directory.page(status, 200)], "waiting": self.directory.waiting(), "told": self.directory.told(reader)}
