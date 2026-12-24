"""What the roll call needs from the outside."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from typing import Any, Mapping, Protocol
from uuid import UUID

from edusync.modules.attendance.domain.school_days import DayOff, SchoolDays


@dataclass(frozen=True, slots=True)
class ClassRoom:
    id: str
    label: str
    section_code: str
    section_label: str
    titular_name: str | None
    mine: bool                      # the person asking is its titular
    pupils: int


class Register(Protocol):
    def days(self) -> SchoolDays:
        """The active year with its days off. LookupError without an active year."""

    def days_off(self) -> list[dict[str, Any]]: ...
    def classes(self) -> list[ClassRoom]: ...
    def pupils(self, class_id: str) -> list[dict[str, Any]]: ...
    def rolls(self, since: date, until: date, class_ids: list[str]) -> list[dict[str, Any]]:
        """Calls of these days: id, class_id, day, moment, taken_by, taken_at."""

    def marks(self, roll_ids: list[str]) -> list[dict[str, Any]]:
        """roll_id, student_id, name, status."""

    def tallies(self, class_ids: list[str]) -> list[dict[str, Any]]:
        """class_id, day, called, absent, late: one line per call of the year."""

    def roll(self, class_id: str, day: date, moment: str) -> dict[str, Any] | None: ...
    def keep(self, class_id: str, day: date, moment: str, marks: Mapping[str, str], taken_at: datetime) -> str | None:
        """The new call, or None when somebody made it first."""

    def correct(self, roll_id: str, student_id: str, old: str, new: str, reason: str) -> None: ...
    def save_settings(self, saturday: bool, twice: frozenset[str]) -> UUID:
        """The school whose days were chosen."""

    def add_day_off(self, day_off: DayOff) -> str: ...
    def withdraw_day_off(self, day_off_id: UUID) -> str | None: ...


class Trail(Protocol):
    def record(self, action: str, entity_type: str, entity_id: Any, facts: Mapping[str, Any]) -> None: ...
