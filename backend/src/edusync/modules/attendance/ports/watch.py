"""What « élèves à suivre » needs from the outside."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Protocol

from edusync.modules.attendance.domain.family_letter import School


@dataclass(frozen=True, slots=True)
class Called:
    """A pupil still at school with at least two absences or lates this year, and every day he was called."""
    student_id: str
    name: str
    class_id: str
    days: tuple[tuple[date, bool, bool], ...]          # day, absent at every call, late


@dataclass(frozen=True, slots=True)
class Contact:
    on: date
    how: str
    note: str
    by: str | None


@dataclass(frozen=True, slots=True)
class Family:
    name: str
    phone: str
    on_portal: bool                                    # the parent entered the parents' application


class WatchDesk(Protocol):
    def called(self, class_ids: list[str]) -> list[Called]: ...
    def excuses(self, student_ids: list[str]) -> list[tuple[str, date, date, str]]:
        """pupil, first day, last day, reason (its code)."""

    def contacts(self, student_ids: list[str]) -> dict[str, Contact]:
        """The latest one of each pupil."""

    def told(self, student_ids: list[str]) -> dict[str, date]:
        """The last day EduSync itself told a parent of an absence or a late."""

    def families(self, student_ids: list[str]) -> dict[str, Family]: ...
    def school(self) -> School: ...
    def keep(self, student_id: str, on: date, how: str, note: str) -> str: ...
