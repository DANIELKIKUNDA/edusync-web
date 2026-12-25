"""What the parents' portal needs inside one school."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from typing import Protocol

from edusync.modules.parents.domain.opening import Opening
from edusync.modules.parents.ports.child_file import ChildFile
from edusync.modules.parents.ports.notices import LetterBox


@dataclass(frozen=True, slots=True)
class Child:
    id: str
    full_name: str
    matricule: str
    class_id: str
    class_label: str
    section_label: str


@dataclass(frozen=True, slots=True)
class Guardian:
    id: str
    full_name: str
    phone: str | None


class ParentRegister(Protocol):
    """The school's side: who has a code, who entered, what is opened."""
    def classes(self) -> list[dict]: ...
    def pupils(self, class_id: str) -> list[dict]:
        """The pupils of a class with the first responsible of the family and the state of his access."""

    def section_of(self, class_id: str) -> str | None: ...
    def guardians(self, class_id: str, student_ids: list[str]) -> list[tuple[Guardian, list[str]]]:
        """The first responsible of each family asked for, with the names of ALL his children in the school."""

    def keep_code(self, guardian: Guardian, phone: str, fingerprint: str, expires_at: datetime) -> str: ...
    def withdraw(self, guardian_id: str, class_id: str) -> bool: ...
    def opening(self) -> Opening: ...
    def save_opening(self, opening: Opening) -> None: ...


class FamilyReadModel(Protocol):
    """The parent's side: read only, and only the children of the families this guardian answers for."""
    box: LetterBox

    def children(self, guardian_id: str) -> list[Child]: ...
    def file(self, child: Child, today: date) -> ChildFile: ...
    def opening(self) -> Opening: ...


class AuditTrail(Protocol):
    def record(self, action: str, entity_type: str, entity_id: str, facts: dict) -> None: ...
