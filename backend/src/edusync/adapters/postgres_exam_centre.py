"""Writes the « Code du Centre » of the Examen d'État (migration 0147)."""
from __future__ import annotations

from uuid import UUID

from sqlalchemy import Connection, text

SAVE = """INSERT INTO pedagogy_exam_centres(school_id,academic_year_id,class_id,code,entered_by) VALUES(:s,:y,:c,:code,:m)
    ON CONFLICT (class_id,academic_year_id) DO UPDATE SET code=EXCLUDED.code, entered_by=EXCLUDED.entered_by, entered_at=now(),
      version=pedagogy_exam_centres.version+1"""


class PostgresExamCentres:
    def __init__(self, conn: Connection):
        self.conn = conn

    def save(self, *, school_id: UUID, academic_year_id: UUID, class_id: UUID, code: str, entered_by: UUID) -> None:
        self.conn.execute(text(SAVE), {"s": str(school_id), "y": str(academic_year_id), "c": str(class_id), "code": code, "m": str(entered_by)})
