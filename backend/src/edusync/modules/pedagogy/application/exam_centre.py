"""Command and queries of the « EXAMEN D'ETAT » frame (ADR-005). The caller has checked the rights on the class."""
from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from edusync.modules.pedagogy.domain.exam_centre import ExamFrame, centre_code
from edusync.modules.pedagogy.ports.exam_centre import ExamCentreRepository, ExamFrameReader


@dataclass(frozen=True, slots=True)
class SaveExamCentreCommand:
    school_id: UUID
    academic_year_id: UUID
    class_id: UUID
    typed_code: str
    entered_by: UUID


@dataclass(frozen=True, slots=True)
class ExamFrameQuery:
    school_id: UUID
    academic_year_id: UUID
    class_id: UUID


def save_exam_centre(command: SaveExamCentreCommand, centres: ExamCentreRepository) -> str:
    code = centre_code(command.typed_code)
    centres.save(school_id=command.school_id, academic_year_id=command.academic_year_id, class_id=command.class_id,
                 code=code, entered_by=command.entered_by)
    return code


def read_centre_code(query: ExamFrameQuery, reader: ExamFrameReader) -> str:
    return reader.centre_code(school_id=query.school_id, academic_year_id=query.academic_year_id, class_id=query.class_id)


def read_exam_frame(query: ExamFrameQuery, reader: ExamFrameReader) -> ExamFrame:
    return reader.frame(school_id=query.school_id, academic_year_id=query.academic_year_id, class_id=query.class_id)
