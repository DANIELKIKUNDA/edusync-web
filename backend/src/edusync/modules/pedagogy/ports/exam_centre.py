from __future__ import annotations

from typing import Protocol
from uuid import UUID

from edusync.modules.pedagogy.domain.exam_centre import ExamFrame


class ExamCentreRepository(Protocol):
    def save(self, *, school_id: UUID, academic_year_id: UUID, class_id: UUID, code: str, entered_by: UUID) -> None: ...


class ExamFrameReader(Protocol):
    def centre_code(self, *, school_id: UUID, academic_year_id: UUID, class_id: UUID) -> str: ...
    def frame(self, *, school_id: UUID, academic_year_id: UUID, class_id: UUID) -> ExamFrame: ...
