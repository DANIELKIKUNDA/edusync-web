"""What the assistant reads before it warns."""
from __future__ import annotations

from sqlalchemy import text

from edusync.adapters.postgres_pedagogy_bell import PostgresPedagogyBell
from edusync.adapters.postgres_pedagogy_calendar import PostgresCalendarReader
from edusync.adapters.postgres_pedagogy_results import PostgresClassReader
from edusync.modules.pedagogy.application.assistant import AssistantHandler
from edusync.modules.pedagogy.application.class_results import ClassSheetQueries, PeriodQueries

SQL_CLASSES = """SELECT c.id,c.label,s.code AS section_code,s.label AS section_label,rc.structure,
      (SELECT m.user_id FROM pedagogy_class_titulars t JOIN school_memberships m ON m.id=t.membership_id AND m.active WHERE t.class_id=c.id) AS titular_user
    FROM school_classes c JOIN school_sections s ON s.id=c.section_id
    JOIN pedagogy_class_links lk ON lk.class_id=c.id JOIN ref_classes rc ON rc.code=lk.ref_class_code
    WHERE c.school_id=:s AND c.academic_year_id=:y AND c.enabled
      AND EXISTS (SELECT 1 FROM pedagogy_programmes p WHERE p.school_id=c.school_id AND p.academic_year_id=c.academic_year_id
                  AND p.ref_class_code=lk.ref_class_code AND p.status='VALIDATED')
    ORDER BY s.code, c.label"""


class PostgresAssistantReader:
    def __init__(self, connection, school_id):
        self.connection, self.s = connection, {"s": str(school_id)}

    def active_year(self):
        row = self.connection.execute(text("SELECT id,label FROM academic_years WHERE school_id=:s AND status='ACTIVE'"), self.s).mappings().first()
        return dict(row) if row else None

    def teachers(self):
        return {(str(r[0]), r[1]): str(r[2]) for r in self.connection.execute(text("""SELECT a.class_id,a.course_code,m.user_id FROM pedagogy_teaching_assignments a
    JOIN school_memberships m ON m.id=a.membership_id AND m.active WHERE a.school_id=:s"""), self.s)}

    def proclaimed(self, year_id):
        return {(str(r[0]), r[1]) for r in self.connection.execute(text("""SELECT class_id,column_code FROM pedagogy_proclamations WHERE school_id=:s AND academic_year_id=:y AND status='PROCLAIMED'"""), {**self.s, "y": str(year_id)})}

    def classes(self, year_id):
        return self.connection.execute(text(SQL_CLASSES), {**self.s, "y": str(year_id)}).mappings().all()


def assistant(connection, school_id) -> AssistantHandler:
    return AssistantHandler(PostgresAssistantReader(connection, school_id), ClassSheetQueries(PostgresClassReader(connection, school_id)),
                            PeriodQueries(PostgresCalendarReader(connection, school_id)), PostgresPedagogyBell(connection, school_id))
