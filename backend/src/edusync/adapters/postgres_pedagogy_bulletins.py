"""SQL of bulletins.py, moved out of the route (architecture of 20/12/2026)."""
from __future__ import annotations

from sqlalchemy import text

SQL_DELIBERATED = """SELECT round, proposals FROM pedagogy_deliberations WHERE school_id=:s AND class_id=:c AND status='APPLIED'"""


class PostgresBulletinsDesk:
    def __init__(self, connection):
        self.connection = connection

    def conduct_settings(self, params):
        return self.connection.execute(text("SELECT late_rule_code,late_threshold,late_penalty,alert_below FROM pedagogy_conduct_settings WHERE school_id=:s"), params).mappings().first()

    def conduct_facts(self, params):
        return self.connection.execute(text("""SELECT f.student_id,f.period_code,f.rule_code,f.points FROM pedagogy_conduct_facts f
            JOIN enrollments e ON e.student_id=f.student_id AND e.academic_year_id=f.academic_year_id AND e.class_id=:c
            WHERE f.school_id=:s AND f.academic_year_id=:y AND f.cancelled_at IS NULL AND f.period_code = ANY(:p)"""), params).mappings()

    def conduct_adjustments(self, params):
        return self.connection.execute(text("""SELECT student_id,period_code,sum(points) FROM pedagogy_conduct_adjustments
        WHERE school_id=:s AND academic_year_id=:y AND period_code = ANY(:p) GROUP BY 1,2"""), params)

    def school_identity(self, params):
        return self.connection.execute(text("SELECT name,city,commune,educational_province,mineduc_code FROM schools WHERE id=:s"), params).mappings().first()

    def pupil_identities(self, params):
        return self.connection.execute(text("""SELECT st.id,st.birth_place,st.birth_date,st.mineduc_id,st.permanent_number
        FROM enrollments e JOIN students st ON st.id=e.student_id WHERE e.school_id=:s AND e.class_id=:c AND e.academic_year_id=:y"""), params).mappings()

    def national_lines(self, params):
        return self.connection.execute(text("""SELECT course_code,has_exam,max_p1,max_p2,max_ex1,max_p3,max_p4,max_ex2,max_p5,max_p6,max_ex3
                FROM ref_programme_lines WHERE class_code=:c AND version_code=:v"""), params).mappings()

    def deliberated_rounds(self, params):
        return self.connection.execute(text(SQL_DELIBERATED), params).mappings()
