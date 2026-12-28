"""What the bulletins of a class are filled from. The caller has checked who may read them."""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any, Protocol
from uuid import UUID

from edusync.modules.pedagogy.domain.bulletin import SchoolHeader
from edusync.modules.pedagogy.domain.exam_centre import ExamFrame

Official = dict[str, tuple[list[int], bool]]


class BulletinReader(Protocol):
    def conduct(self, class_id: UUID, year_id: UUID, structure: str, periods: Sequence[str]) -> dict[str, dict[str, int]]:
        """Points of the conduct per pupil and simple period; a pupil without any fact is absent."""

    def school(self) -> SchoolHeader: ...
    def identities(self, class_id: UUID, year_id: UUID) -> dict[str, Mapping[str, Any]]: ...

    def official(self, ref_class: str | None) -> Official:
        """What the State's page prints for the class: the maxima P1 … EX3 and the exam of each course."""

    def rounds(self, class_id: UUID) -> dict[int, dict[str, dict]]:
        """The deliberations validated for the class: round → pupil → proposal."""

    def exam(self, class_id: UUID, year_id: UUID) -> ExamFrame: ...
