"""What the results of a class are computed from."""
from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from datetime import date
from typing import Any, Protocol
from uuid import UUID

Row = Mapping[str, Any]


class ClassReader(Protocol):
    def class_(self, class_id: UUID, year_id: UUID, membership_id: UUID | None) -> Row | None: ...
    def programme(self, programme_id: UUID) -> Sequence[Row]: ...
    def pupils(self, class_id: UUID, year_id: UUID) -> Sequence[Row]: ...
    def marks(self, class_id: UUID, year_id: UUID) -> Iterable[Row]: ...
    def arrivals(self, class_id: UUID, year_id: UUID) -> dict[str, date | None]: ...

    def caught_up(self, class_id: UUID, year_id: UUID) -> set[tuple[str, str, str]]:
        """(pupil, course, period) of the marks given as « rattrapage »."""


class CalendarReader(Protocol):
    def periods(self, year_id: UUID, structure: str) -> tuple[bool, list[Row]] | None:
        """(is the calendar validated, its periods); None when the school has not saved it."""
