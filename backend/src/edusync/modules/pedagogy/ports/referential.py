from __future__ import annotations

from typing import Any, Protocol

from edusync.modules.pedagogy.domain.referential import Referential


class ReferentialStore(Protocol):
    def checksum(self, version: str) -> str | None: ...

    def replace(self, ref: Referential, lines: list[dict[str, Any]]) -> None:
        """The whole version, in the same transaction."""
