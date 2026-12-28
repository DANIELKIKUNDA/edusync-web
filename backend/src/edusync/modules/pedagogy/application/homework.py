"""The teacher gives homework in his own courses, and withdraws a mistake."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from edusync.modules.pedagogy.domain.homework import KEPT, check_teaches, homework
from edusync.modules.pedagogy.ports.homework import HomeworkDesk, HomeworkReader, Trail


@dataclass(slots=True)
class HomeworkQueries:
    reader: HomeworkReader
    today: date

    def mine(self) -> dict:
        return {"today": self.today, "items": self.reader.mine(self.today - KEPT)}


@dataclass(frozen=True, slots=True)
class GiveHomework:
    class_id: str
    course_code: str
    body: str
    given_on: date
    due_on: date


@dataclass(slots=True)
class HomeworkHandler:
    desk: HomeworkDesk
    trail: Trail

    def give(self, c: GiveHomework) -> dict:
        given = homework(c.class_id, c.course_code, c.body, c.given_on, c.due_on)
        check_teaches(self.desk.teaches(given.class_id, given.course_code))
        homework_id = self.desk.add(given)
        self.trail.record("HOMEWORK_GIVEN", "Homework", homework_id, {"class_id": given.class_id, "course": given.course_code, "due_on": given.due_on})
        return {"id": homework_id}

    def withdraw(self, homework_id: str) -> dict:
        if not self.desk.withdraw(homework_id):
            raise LookupError("Devoir introuvable.")
        self.trail.record("HOMEWORK_WITHDRAWN", "Homework", homework_id, {})
        return {"id": homework_id}
