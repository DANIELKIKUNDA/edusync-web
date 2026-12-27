"""What the palmarès reads: nothing is written."""
from __future__ import annotations

from collections.abc import Collection, Mapping
from typing import Any, Protocol
from uuid import UUID

Row = Mapping[str, Any]


class HonoursReader(Protocol):
    def sections(self, year_id: UUID) -> list[Row]:
        """code, label (as the school writes it), official, rank, classes, structure: every section of the school with a class this year, the maternelle included."""

    def classes(self, year_id: UUID, section_code: str) -> list[Row]:
        """id, label, level, option, cycle, structure, has_programme, in the order of the school."""

    def proclaimed(self, year_id: UUID) -> dict[str, dict[str, int]]:
        """section → column → number of classes whose list is in force."""

    def lists(self, year_id: UUID, column: str) -> dict[UUID, Row]:
        """class → snapshot, proclaimed_at: the lists in force only."""

    def decisions(self, year_id: UUID) -> dict[UUID, dict[int, list[Row]]]:
        """class → round → what the conseil de classe decided, pupil by pupil."""

    def rolls(self, year_id: UUID, section_code: str) -> dict[UUID, list[Row]]:
        """class → student_id, name, sex, left (ABANDON, DECEASED, TRANSFERRED or None), by name."""

    def titulars(self, year_id: UUID) -> dict[UUID, str]:
        """class → the account of its titular."""


class Names(Protocol):
    def find(self, user_ids: Collection[str]) -> Mapping[str, str]: ...
