"""Read model of the « EXAMEN D'ETAT » frame: the code of the centre and the E13 applied to the class."""
from __future__ import annotations

from uuid import UUID

from sqlalchemy import Connection, text

from edusync.modules.pedagogy.domain.exam_centre import ExamFrame

CENTRE = "SELECT code FROM pedagogy_exam_centres WHERE school_id=:s AND class_id=:c AND academic_year_id=:y"
E13 = "SELECT maximum, items FROM pedagogy_e13 WHERE school_id=:s AND class_id=:c AND academic_year_id=:y AND status='APPLIED'"


class PostgresExamFrameReader:
    def __init__(self, conn: Connection):
        self.conn = conn

    def centre_code(self, *, school_id: UUID, academic_year_id: UUID, class_id: UUID) -> str:
        return self.conn.execute(text(CENTRE), {"s": str(school_id), "c": str(class_id), "y": str(academic_year_id)}).scalar_one_or_none() or ""

    def frame(self, *, school_id: UUID, academic_year_id: UUID, class_id: UUID) -> ExamFrame:
        e13 = self.conn.execute(text(E13), {"s": str(school_id), "c": str(class_id), "y": str(academic_year_id)}).mappings().first()
        marks = {i["student_id"]: (i["total"], e13["maximum"], i["percent"]) for i in e13["items"]} if e13 else {}
        return ExamFrame(centre_code=self.centre_code(school_id=school_id, academic_year_id=academic_year_id, class_id=class_id), marks=marks)
