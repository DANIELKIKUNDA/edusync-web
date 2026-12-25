"""What a parent reads. Every read starts from HIS links: a child of another family does not exist for him."""
from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import AbstractContextManager, contextmanager
from dataclasses import asdict
from datetime import date

from edusync.modules.parents.application.child import ChildQueries
from edusync.modules.parents.ports.gate import Link
from edusync.modules.parents.ports.school import FamilyReadModel

OpenSchool = Callable[[str], AbstractContextManager[FamilyReadModel]]


class FamilyQueries:
    def __init__(self, links: list[Link], open_school: OpenSchool):
        self.links, self.open_school = links, open_school

    def children(self) -> list[dict]:
        out: dict[tuple[str, str], dict] = {}
        for link in self.links:
            with self.open_school(link.school_id) as family:
                opening = asdict(family.opening().with_modules(finance=link.finance, pedagogy=link.pedagogy))
                for child in family.children(link.guardian_id):
                    out.setdefault((link.school_id, child.id), {**asdict(child), "school": {"id": link.school_id, "name": link.school_name}, "opened": opening})
        return sorted(out.values(), key=lambda c: (c["school"]["name"], c["full_name"]))

    def letters(self) -> list[dict]:
        out: list[dict] = []
        for link in self.links:
            with self.open_school(link.school_id) as family:
                out += [{**letter, "school": link.school_name} for letter in family.box.letters(link.guardian_id)]
        return sorted(out, key=lambda letter: letter["sent_at"], reverse=True)

    def read_letter(self, letter_id: str) -> None:
        for link in self.links:
            with self.open_school(link.school_id) as family:
                if family.box.mark_read(link.guardian_id, letter_id):
                    return
        raise LookupError("Message introuvable.")

    @contextmanager
    def child(self, student_id: str, today: date) -> Iterator[ChildQueries]:
        """The file of one of HIS children; the check and the reads are made in the same transaction."""
        for link in self.links:
            with self.open_school(link.school_id) as family:
                for child in family.children(link.guardian_id):
                    if child.id == student_id:
                        yield ChildQueries(family.file(child, today), family.opening().with_modules(finance=link.finance, pedagogy=link.pedagogy), today)
                        return
        raise LookupError("Élève introuvable.")
