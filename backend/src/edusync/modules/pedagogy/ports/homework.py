"""What the homework of one teacher reads and writes, in the school year in progress."""
from __future__ import annotations

from datetime import date
from typing import Protocol

from edusync.modules.pedagogy.domain.homework import Homework


class HomeworkReader(Protocol):
    def mine(self, since: date) -> list[dict]:
        """What he gave since that day and did not withdraw: id, class, course, body, given_on, due_on. The latest first."""


class HomeworkDesk(HomeworkReader, Protocol):
    def teaches(self, class_id: str, course_code: str) -> bool: ...
    def add(self, h: Homework) -> str: ...
    def withdraw(self, homework_id: str) -> bool:
        """False when it is not his. Withdrawn twice: still true."""


class Trail(Protocol):
    def record(self, action: str, entity_type: str, entity_id: str, facts: dict) -> None: ...
