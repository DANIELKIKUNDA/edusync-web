"""What the archive of documents needs, besides the storage of the bytes (shared.application.object_storage)."""
from __future__ import annotations

from typing import Any, Mapping, Protocol


class GenerationLog(Protocol):
    def record(self, facts: Mapping[str, Any]) -> None:
        """A failure here never undoes the work that produced the document."""

    def record_official(self, facts: Mapping[str, Any]) -> None:
        """A failure here is raised: a numbered report is archived or does not exist."""
