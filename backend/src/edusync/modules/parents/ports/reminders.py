"""What the fees reminders need: the evening to look at (worker), the choices of the school (its screen)."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from typing import Protocol

from edusync.modules.attendance.domain.school_days import SchoolDays
from edusync.modules.parents.domain.money import Charge
from edusync.modules.parents.domain.notices import Words
from edusync.modules.parents.domain.reminders import Family, Rhythm
from edusync.modules.parents.ports.notices import Fact, Reader


@dataclass(frozen=True, slots=True)
class Owing:
    readers: tuple[Reader, ...]                    # the parents who entered the portal, for this pupil
    charges: tuple[Charge, ...]
    family: Family


class ReminderWork(Protocol):
    def waiting(self, now: datetime) -> list[str]:
        """The schools with reminders switched on, not looked at yet this evening."""

    def take_evening(self, school_id: str, day: date) -> bool:
        """False when another worker has it."""

    def close_evening(self, school_id: str, day: date, step: str | None, told: int) -> None: ...
    def rhythm(self, school_id: str) -> Rhythm: ...
    def days(self, school_id: str) -> SchoolDays | None: ...
    def owing(self, school_id: str) -> list[Owing]: ...
    def write(self, fact: Fact, words: Words) -> None: ...


class ReminderChoices(Protocol):
    def rhythm(self) -> Rhythm: ...
    def save_rhythm(self, rhythm: Rhythm) -> None: ...
    def days(self) -> SchoolDays | None: ...
