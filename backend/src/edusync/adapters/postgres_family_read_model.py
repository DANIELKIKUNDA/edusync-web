"""What a parent reads in one school: always from the families his guardian answers for. Read only."""
from __future__ import annotations

from sqlalchemy import text

from edusync.adapters.postgres_child_file import PostgresChildFile
from edusync.adapters.postgres_parent_notices import PostgresLetterBox
from edusync.modules.parents.domain.opening import Opening
from edusync.modules.parents.ports.school import Child


def opening_of(conn, school_id) -> Opening:
    row = conn.execute(text("SELECT payments,bulletins,attendance,conduct,homework,bulletin_rule FROM parent_portal_settings WHERE school_id=:s"),
                       {"s": str(school_id)}).mappings().first()
    return Opening(**row) if row else Opening()


class PostgresFamilyReadModel:
    def __init__(self, conn, school_id, cashiers=None):
        self.conn, self.school_id, self.cashiers = conn, str(school_id), cashiers
        self.box = PostgresLetterBox(conn, school_id)

    def opening(self):
        return opening_of(self.conn, self.school_id)

    def children(self, guardian_id):
        return [Child(**r) for r in self.conn.execute(text("""
            SELECT DISTINCT st.id::text AS id,concat_ws(' ',st.last_name,st.middle_name,st.first_name) AS full_name,st.matricule,
                   c.id::text AS class_id,c.label AS class_label,sec.label AS section_label
            FROM family_guardians f JOIN students st ON st.family_id=f.family_id AND st.school_id=f.school_id AND st.status='ACTIVE'
            JOIN enrollments e ON e.student_id=st.id AND e.school_id=st.school_id AND e.status='VALIDATED'
            JOIN academic_years y ON y.id=e.academic_year_id AND y.status='ACTIVE'
            JOIN school_classes c ON c.id=e.class_id JOIN school_sections sec ON sec.id=c.section_id
            WHERE f.school_id=:s AND f.guardian_id=:g AND f.active ORDER BY 2"""), {"s": self.school_id, "g": str(guardian_id)}).mappings()]

    def file(self, child, today):
        return PostgresChildFile(self.conn, self.school_id, child.id, child.class_id, today, self.cashiers)
