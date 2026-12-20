"""Sections, classes and running assignments used to authorize a change on an agent."""
from __future__ import annotations

from sqlalchemy import text

from edusync.adapters.postgres_personnel import PostgresPersonnelRepository
from edusync.modules.personnel.domain.scope import ClassPlace


class PostgresStaffPlaces:
    def __init__(self, conn, school_id):
        self.conn, self.school_id = conn, school_id

    def _run(self, sql, **params):
        return self.conn.execute(text(sql), {"s": self.school_id, **params})

    def _rows(self, sql, **params):
        return [dict(r) for r in self._run(sql, **params).mappings().all()]

    def section(self, section_id):
        row = self._run("SELECT upper(code) FROM school_sections WHERE school_id=:s AND id=:i", i=section_id).first()
        return row[0] if row else None

    def klass(self, class_id):
        row = self._run("""SELECT upper(sc.code),upper(ss.code),ss.id FROM school_classes sc
            JOIN school_sections ss ON ss.id=sc.section_id AND ss.school_id=sc.school_id WHERE sc.school_id=:s AND sc.id=:i""", i=class_id).first()
        return ClassPlace(*row) if row else None

    def hold_agent(self, staff_id):
        return self._run("SELECT id FROM staff_members WHERE school_id=:s AND id=:i FOR UPDATE", i=staff_id).first() is not None

    def visible(self, staff_id, scopes):
        seen = PostgresPersonnelRepository(self.conn)._visible_staff_ids(self.school_id, scopes)
        return seen is not None and staff_id in seen

    def running_assignments(self, staff_id):
        return self._rows("""SELECT a.scope_type,upper(a.scope_value) AS scope_value,upper(ss.code) AS section_code,upper(sc.code) AS class_code
            FROM staff_assignments a
            LEFT JOIN school_sections ss ON ss.id=a.section_id AND ss.school_id=a.school_id
            LEFT JOIN school_classes sc ON sc.id=a.class_id AND sc.school_id=a.school_id
            WHERE a.school_id=:s AND a.staff_id=:i AND (a.end_date IS NULL OR a.end_date>CURRENT_DATE)
            FOR SHARE OF a""", i=staff_id)

    def open_sections(self):
        return self._rows("SELECT id,code,label FROM school_sections WHERE school_id=:s AND enabled=true ORDER BY label")

    def open_classes(self):
        return self._rows("""SELECT c.id,c.code,c.label,c.section_id,s.code section_code,s.label section_label
            FROM school_classes c JOIN school_sections s ON s.id=c.section_id AND s.school_id=c.school_id
            JOIN academic_years y ON y.id=c.academic_year_id AND y.school_id=c.school_id
            WHERE c.school_id=:s AND c.enabled=true AND y.status='ACTIVE' ORDER BY s.label,c.label""")
