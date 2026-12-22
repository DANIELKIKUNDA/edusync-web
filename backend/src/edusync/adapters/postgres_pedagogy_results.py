"""SQL of results.py, moved out of the route (architecture of 20/12/2026)."""
from __future__ import annotations

from sqlalchemy import text

SQL_ARRIVALS = """SELECT student_id,enrolled_on FROM enrollments WHERE school_id=:s AND class_id=:c AND academic_year_id=:y
    AND status IN ('VALIDATED','COMPLETED')"""
SQL_TEACHERS = """SELECT a.course_code,a.membership_id,m.user_id FROM pedagogy_teaching_assignments a
    JOIN school_memberships m ON m.id=a.membership_id WHERE a.class_id=:c"""
SQL_CATCH_UP = """SELECT DISTINCT g.student_id,g.course_code,g.period_code FROM pedagogy_grades g
    JOIN pedagogy_grade_history h ON h.grade_id=g.id AND h.source='RATTRAPAGE' WHERE g.school_id=:s AND g.class_id=:c AND g.academic_year_id=:y"""


class PostgresResultsDesk:
    def __init__(self, connection):
        self.connection = connection

    def class_context(self, params):
        return self.connection.execute(text("""SELECT c.id,c.label,s.code AS section_code,s.label AS section_label,rc.structure,rc.section_code AS ref_section,
          rc.code AS ref_class_code,rc.label AS ref_class_label,rc.cycle,
          (SELECT p.id FROM pedagogy_programmes p WHERE p.school_id=c.school_id AND p.academic_year_id=c.academic_year_id
             AND p.ref_class_code=l.ref_class_code AND p.status='VALIDATED') AS programme_id,
          EXISTS (SELECT 1 FROM pedagogy_class_titulars t WHERE t.class_id=c.id AND t.membership_id=:m) AS is_titular
        FROM school_classes c JOIN school_sections s ON s.id=c.section_id
        LEFT JOIN pedagogy_class_links l ON l.class_id=c.id LEFT JOIN ref_classes rc ON rc.code=l.ref_class_code
        WHERE c.id=:c AND c.school_id=:s AND c.academic_year_id=:y"""), params).mappings().first()

    def programme_lines(self, params):
        return self.connection.execute(text("""SELECT l.course_code,k.label,l.sort_order,l.calculable,l.has_exam,l.domain,l.subdomain,
          l.max_p1,l.max_p2,l.max_ex1,l.max_p3,l.max_p4,l.max_ex2,l.max_p5,l.max_p6,l.max_ex3
        FROM pedagogy_programme_lines l JOIN ref_courses k ON k.code=l.course_code WHERE l.programme_id=:p ORDER BY l.sort_order"""), params).mappings().all()

    def pupils(self, params):
        return self.connection.execute(text("""SELECT st.id,st.last_name,st.middle_name,st.first_name,st.gender,st.status
        FROM enrollments e JOIN students st ON st.id=e.student_id
        WHERE e.school_id=:s AND e.class_id=:c AND e.academic_year_id=:y AND e.status IN ('VALIDATED','COMPLETED')
        ORDER BY st.last_name, st.middle_name NULLS FIRST, st.first_name"""), params).mappings().all()

    def class_grades(self, params):
        return self.connection.execute(text("""SELECT student_id,course_code,period_code,status,value FROM pedagogy_grades
        WHERE school_id=:s AND class_id=:c AND academic_year_id=:y"""), params).mappings()

    def arrivals(self, params):
        return self.connection.execute(text(SQL_ARRIVALS), params)

    def course_teachers(self, params):
        return self.connection.execute(text(SQL_TEACHERS), params).mappings().all()

    def caught_up_marks(self, params):
        return self.connection.execute(text(SQL_CATCH_UP), params)
