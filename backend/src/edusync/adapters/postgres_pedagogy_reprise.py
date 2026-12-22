"""SQL of reprise.py, moved out of the route (architecture of 20/12/2026)."""
from __future__ import annotations

from sqlalchemy import text

from edusync.modules.pedagogy.domain import grades as gd

cols = ",".join(f"l.{c}" for c in gd.COLUMN_OF.values())     # the mark columns, from the domain



class PostgresRepriseDesk:
    def __init__(self, connection):
        self.connection = connection

    def class_context(self, params):
        return self.connection.execute(text("""SELECT c.id,c.label,s.code AS section_code,rc.structure,
          (SELECT p.id FROM pedagogy_programmes p WHERE p.school_id=c.school_id AND p.academic_year_id=c.academic_year_id
             AND p.ref_class_code=l.ref_class_code AND p.status='VALIDATED') AS programme_id,
          EXISTS (SELECT 1 FROM pedagogy_class_titulars t WHERE t.class_id=c.id AND t.membership_id=:m) AS is_titular
        FROM school_classes c JOIN school_sections s ON s.id=c.section_id
        LEFT JOIN pedagogy_class_links l ON l.class_id=c.id LEFT JOIN ref_classes rc ON rc.code=l.ref_class_code
        WHERE c.id=:c AND c.school_id=:s AND c.academic_year_id=:y"""), params).mappings().first()

    def programme_lines(self, params):
        return self.connection.execute(text(f"""SELECT l.course_code,k.label,l.has_exam,{cols} FROM pedagogy_programme_lines l
        JOIN ref_courses k ON k.code=l.course_code WHERE l.programme_id=:p AND l.calculable AND l.taught ORDER BY l.sort_order"""), params).mappings()

    def pupils(self, params):
        return self.connection.execute(text("""SELECT st.id,concat_ws(' ',st.last_name,st.middle_name,st.first_name) AS name
            FROM enrollments e JOIN students st ON st.id=e.student_id
            WHERE e.school_id=:s AND e.class_id=:c AND e.academic_year_id=:y AND e.status IN ('VALIDATED','COMPLETED')
              AND coalesce(st.status,'ACTIVE') NOT IN ('TRANSFERRED','ABANDON')
            ORDER BY st.last_name, st.middle_name NULLS FIRST, st.first_name"""), params).mappings().all()

    def class_grades(self, params):
        return self.connection.execute(text("""SELECT student_id,course_code,period_code,status,value,version FROM pedagogy_grades
                WHERE school_id=:s AND class_id=:c AND academic_year_id=:y"""), params).mappings()

    def is_enrolled(self, params):
        return self.connection.execute(text("""SELECT 1 FROM enrollments e JOIN students st ON st.id=e.student_id WHERE e.school_id=:s AND e.class_id=:c
            AND e.student_id=:st AND e.academic_year_id=:y AND e.status IN ('VALIDATED','COMPLETED')
            AND coalesce(st.status,'ACTIVE') NOT IN ('TRANSFERRED','ABANDON')"""), params).first()

    def locked_grade(self, params):
        return self.connection.execute(text("""SELECT id,status,value,version FROM pedagogy_grades WHERE class_id=:c AND student_id=:st AND course_code=:k
            AND period_code=:p FOR UPDATE"""), params).mappings().first()

    def last_grade_source(self, params):
        return self.connection.execute(text("""SELECT source FROM pedagogy_grade_history WHERE grade_id=:g
            ORDER BY changed_at DESC, id DESC LIMIT 1"""), params).scalar()
