"""What the parent reads about one child. Each read is short and asks only for this pupil."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Protocol

from edusync.modules.parents.domain.homework import Task
from edusync.modules.parents.domain.money import Charge
from edusync.modules.parents.domain.presence import Missed
from edusync.modules.parents.domain.school_results import Course


@dataclass(frozen=True, slots=True)
class Proclaimed:
    """One column read out to the pupils: only then a parent sees it."""
    code: str
    label: str
    proclaimed_on: date
    status: str                      # CLASSE | NON_CLASSE
    place: int | None
    ranked: int
    total: int | None
    maximum: int
    percent: str
    courses: list[Course]


class ChildFile(Protocol):
    def charges(self) -> list[Charge]: ...
    def payments(self) -> list[dict]:
        """The latest first, a cancelled receipt marked as such."""

    def receipt(self, payment_id: str) -> bytes:
        """The school's receipt of one of these payments (PDF), marked as the parent's copy."""

    def proclaimed(self) -> list[Proclaimed]: ...
    def has_bulletin(self) -> bool:
        """Is the State's page of this class ready?"""

    def bulletin(self, proclaimed: list[Proclaimed]) -> bytes:
        """The official bulletin (PDF) of this pupil, written with these columns only."""

    def homework(self, since: date) -> list[Task]:
        """The homework of his class to give in from that day on."""

    def days_called(self) -> int: ...
    def missed(self) -> list[Missed]: ...
    def conduct(self) -> list[dict]:
        """Period by period: the points out of 100 and what changed them; never the note of a staff member."""
