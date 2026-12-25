"""What the conduct needs from the roll calls."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Protocol

from edusync.modules.attendance.domain.conduct import Fact, Missed
from edusync.modules.attendance.domain.school_days import SchoolDays


@dataclass(frozen=True, slots=True)
class Price:
    """The rule of the school's conduct scale."""
    code: str
    label: str
    points: int


class CallsForConduct(Protocol):
    def days(self) -> SchoolDays: ...

    def scale(self) -> dict[str, Price]:
        """ABSENCE and LATE → the school's rule; a rule the school removed is not there."""

    def missed(self, class_ids: list[str], since: date, until: date) -> list[Missed]: ...
    def excused(self, student_ids: list[str], since: date, until: date) -> list[tuple[str, date, date]]: ...
    def reported(self, student_ids: list[str], since: date, until: date) -> set[tuple[str, date, str]]:
        """What the members reported by hand: pupil, day, kind."""

    def classes_of(self, structure: str) -> list[str]: ...
    def write(self, period: str, fact: Fact, price: Price) -> None: ...
    def withdraw(self, class_ids: list[str], period: str, reason: str) -> None: ...
