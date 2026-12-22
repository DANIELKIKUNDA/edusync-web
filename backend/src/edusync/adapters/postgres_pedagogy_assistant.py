"""SQL of assistant.py, moved out of the route (architecture of 20/12/2026)."""
from __future__ import annotations

from sqlalchemy import text

SQL_SENT = """SELECT 1 FROM notifications WHERE school_id=:s AND user_id=:u AND category='PEDAGOGIE' AND title=:t AND body=:b
    AND created_at > now() - interval '2 days' LIMIT 1"""
SQL_NOTIFY = """INSERT INTO notifications(school_id,user_id,category,severity,title,body,link_path)
    VALUES(:s,:u,'PEDAGOGIE','INFO',:t,:b,'/pedagogie')"""
SQL_TEACHERS = """SELECT a.class_id,a.course_code,m.user_id FROM pedagogy_teaching_assignments a
    JOIN school_memberships m ON m.id=a.membership_id AND m.active WHERE a.school_id=:s"""
SQL_PROCLAIMED = """SELECT class_id,column_code FROM pedagogy_proclamations WHERE school_id=:s AND academic_year_id=:y AND status='PROCLAIMED'"""
SQL_CLASSES = """SELECT c.id,c.label,s.code AS section_code,s.label AS section_label,rc.structure,
      (SELECT m.user_id FROM pedagogy_class_titulars t JOIN school_memberships m ON m.id=t.membership_id AND m.active WHERE t.class_id=c.id) AS titular_user
    FROM school_classes c JOIN school_sections s ON s.id=c.section_id
    JOIN pedagogy_class_links lk ON lk.class_id=c.id JOIN ref_classes rc ON rc.code=lk.ref_class_code
    WHERE c.school_id=:s AND c.academic_year_id=:y AND c.enabled
      AND EXISTS (SELECT 1 FROM pedagogy_programmes p WHERE p.school_id=c.school_id AND p.academic_year_id=c.academic_year_id
                  AND p.ref_class_code=lk.ref_class_code AND p.status='VALIDATED')
    ORDER BY s.code, c.label"""
SQL_ARRIVALS = """SELECT student_id,enrolled_on FROM enrollments WHERE school_id=:s AND class_id=:c AND academic_year_id=:y
    AND status IN ('VALIDATED','COMPLETED')"""
SQL_CATCH_UP = """SELECT DISTINCT g.student_id,g.course_code,g.period_code FROM pedagogy_grades g
    JOIN pedagogy_grade_history h ON h.grade_id=g.id AND h.source='RATTRAPAGE' WHERE g.school_id=:s AND g.class_id=:c"""


class PostgresAssistantDesk:
    def __init__(self, connection):
        self.connection = connection

    def already_sent(self, params):
        return self.connection.execute(text(SQL_SENT), params).first()

    def notify(self, params):
        return self.connection.execute(text(SQL_NOTIFY), params)

    def active_year_row(self, params):
        return self.connection.execute(text("SELECT id,label FROM academic_years WHERE school_id=:s AND status='ACTIVE'"), params).mappings().first()

    def teachers(self, params):
        return self.connection.execute(text(SQL_TEACHERS), params)

    def proclaimed_columns(self, params):
        return self.connection.execute(text(SQL_PROCLAIMED), params)

    def classes(self, params):
        return self.connection.execute(text(SQL_CLASSES), params).mappings().all()

    def arrivals(self, params):
        return self.connection.execute(text(SQL_ARRIVALS), params)

    def caught_up_marks(self, params):
        return self.connection.execute(text(SQL_CATCH_UP), params)
