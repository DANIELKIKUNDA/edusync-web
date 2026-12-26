"""What the reminders and the assistant read, and the bell they ring."""
from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from datetime import date
from typing import Any, Protocol
from uuid import UUID

Row = Mapping[str, Any]


class PedagogyBell(Protocol):
    def tell(self, user_id: str, title: str, body: str, *, not_again_within_days: int) -> bool:
        """False when the same message was already given."""

    def tell_direction(self, section_code: str, title: str, body: str, *, right: str, key: str) -> int:
        """The people who hold this right in the section; the number told."""


class FollowupReader(Protocol):
    def active_year(self) -> UUID | None: ...
    def cells(self, year_id: UUID, structure: str, period: str) -> Iterable[Row]:
        """Each course of each class: its teacher, its maxima, present pupils and marks given."""

    def periods_ending(self, year_id: UUID, start: date, end: date) -> Sequence[Row]: ...


class AssistantReader(Protocol):
    def active_year(self) -> dict[str, Any] | None: ...
    def teachers(self) -> dict[tuple[str, str], str]:
        """(class, course) → user."""

    def proclaimed(self, year_id: UUID) -> set[tuple[str, str]]: ...
    def classes(self, year_id: UUID) -> Sequence[Row]: ...
