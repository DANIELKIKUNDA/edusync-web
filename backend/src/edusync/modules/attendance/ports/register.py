"""What the roll call needs from the outside."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from typing import Any, Mapping, Protocol
from uuid import UUID

from edusync.modules.attendance.domain.absence import Excuse
from edusync.modules.attendance.domain.roster import Pupil
from edusync.modules.attendance.domain.school_days import DayOff, SchoolDays


@dataclass(frozen=True, slots=True)
class Cover:
    id: str
    name: str | None
    mine: bool                      # the person asking is the replacement
    starts_on: date
    ends_on: date


@dataclass(frozen=True, slots=True)
class ClassRoom:
    id: str
    label: str
    section_code: str
    section_label: str
    titular_name: str | None
    mine: bool                      # the person asking is its titular
    pupils: int
    cover: Cover | None = None      # who replaces the titular that day


class Register(Protocol):
    def days(self) -> SchoolDays:
        """The active year with its days off. LookupError without an active year."""

    def days_off(self) -> list[dict[str, Any]]: ...
    def classes(self, day: date) -> list[ClassRoom]:
        """The classes of the year, with who replaces the titular that day."""

    def members(self, class_id: str) -> list[Pupil]:
        """Everybody who was in this class this year, with the days he entered and left, by name."""

    def marks_of(self, student_ids: list[str]) -> list[dict[str, Any]]:
        """class_id, student_id, day, moment, status: every mark of these pupils this year, in all their classes."""

    def rolls(self, since: date, until: date, class_ids: list[str]) -> list[dict[str, Any]]:
        """Calls of these days: id, class_id, day, moment, taken_by, taken_at."""

    def marks(self, roll_ids: list[str]) -> list[dict[str, Any]]:
        """roll_id, student_id, name, status."""

    def presences(self, roll_ids: list[str]) -> list[dict[str, Any]]:
        """month (YYYY-MM), student_id, present, late: how many times in these calls."""

    def roll(self, class_id: str, day: date, moment: str) -> dict[str, Any] | None: ...
    def keep(self, class_id: str, day: date, moment: str, marks: Mapping[str, str], taken_at: datetime) -> str | None:
        """The new call, or None when somebody made it first."""

    def correct(self, roll_id: str, student_id: str, old: str, new: str, reason: str) -> None: ...
    def excuses(self, since: date, until: date, student_ids: list[str]) -> list[dict[str, Any]]:
        """id, student_id, starts_on, ends_on, reason, note; the latest first."""

    def excuse(self, student_id: str, e: Excuse) -> str: ...
    def withdraw_excuse(self, excuse_id: UUID, student_id: str) -> bool: ...
    def callers(self) -> list[dict[str, Any]]:
        """membership_id, name: the members whose role lets them call the roll."""

    def entrust(self, class_id: str, membership_id: UUID, starts_on: date, ends_on: date) -> str:
        """The new cover; those it overlaps are withdrawn."""

    def withdraw_cover(self, class_id: str, cover_id: UUID) -> bool: ...
    def save_settings(self, saturday: bool, twice: frozenset[str]) -> UUID:
        """The school whose days were chosen."""

    def add_day_off(self, day_off: DayOff) -> str: ...
    def withdraw_day_off(self, day_off_id: UUID) -> str | None: ...


class Trail(Protocol):
    def record(self, action: str, entity_type: str, entity_id: Any, facts: Mapping[str, Any]) -> None: ...
