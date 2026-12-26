from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any, Protocol
from uuid import UUID

from edusync.modules.pedagogy.domain.class_change import MovedMark


class PupilMarks(Protocol):
    def maxima(self, class_id: UUID) -> dict[str, dict[str, int]]:
        """course → period → maximum, for the courses the class teaches."""

    def taken(self, class_id: UUID) -> set[tuple[str, str]]: ...
    def in_class(self, class_id: UUID) -> Sequence[Mapping[str, Any]]:
        """Locked."""

    def move(self, moved: MovedMark, to_class_id: UUID) -> None:
        """The mark and the line of its history."""
