from __future__ import annotations

from typing import Any, Protocol
from uuid import UUID

from edusync.modules.personnel.domain.scope import ClassPlace


class StaffPlaces(Protocol):
    """Sections and classes of the school, and the agent being placed or edited."""

    def section(self, section_id: UUID | None) -> str | None: ...

    def klass(self, class_id: UUID | None) -> ClassPlace | None: ...

    def hold_agent(self, staff_id: UUID) -> bool:
        """Locks the agent: placing and editing the same agent are done one after the other. False: unknown in this school."""

    def visible(self, staff_id: UUID, scopes: tuple[tuple[str, str | None], ...]) -> bool: ...

    def running_assignments(self, staff_id: UUID) -> list[dict[str, Any]]:
        """EVERY running assignment, for the authorization check only: never returned to the caller."""

    def open_sections(self) -> list[dict[str, Any]]: ...

    def open_classes(self) -> list[dict[str, Any]]: ...
