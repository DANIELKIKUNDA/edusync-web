"""The programme, the pupils and the marks of a class."""
from __future__ import annotations

from sqlalchemy import text


class PostgresClassReader:
    def __init__(self, connection, school_id):
        self.connection, self.s = connection, {"s": str(school_id)}

    def _of(self, class_id, year_id):
        return {**self.s, "c": str(class_id), "y": str(year_id)}

    def class_(self, class_id, year_id, membership_id):
        return self.connection.execute(text("""SELECT c.id,c.label,s.code AS section_code,s.label AS section_label,rc.structure,rc.section_code AS ref_section,
          rc.code AS ref_class_code,rc.label AS ref_class_label,rc.cycle,
          (SELECT p.id FROM pedagogy_programmes p WHERE p.school_id=c.school_id AND p.academic_year_id=c.academic_year_id
             AND p.ref_class_code=l.ref_class_code AND p.status='VALIDATED') AS programme_id,
          EXISTS (SELECT 1 FROM pedagogy_class_titulars t WHERE t.class_id=c.id AND t.membership_id=:m) AS is_titular
        FROM school_classes c JOIN school_sections s ON s.id=c.section_id
        LEFT JOIN pedagogy_class_links l ON l.class_id=c.id LEFT JOIN ref_classes rc ON rc.code=l.ref_class_code
        WHERE c.id=:c AND c.school_id=:s AND c.academic_year_id=:y"""), {**self._of(class_id, year_id), "m": str(membership_id) if membership_id else None}).mappings().first()

    def programme(self, programme_id):
        return self.connection.execute(text("""SELECT l.course_code,k.label,l.sort_order,l.calculable,l.has_exam,l.domain,l.subdomain,
          l.max_p1,l.max_p2,l.max_ex1,l.max_p3,l.max_p4,l.max_ex2,l.max_p5,l.max_p6,l.max_ex3
        FROM pedagogy_programme_lines l JOIN ref_courses k ON k.code=l.course_code WHERE l.programme_id=:p ORDER BY l.sort_order"""), {"p": str(programme_id)}).mappings().all()

    def pupils(self, class_id, year_id):
        return self.connection.execute(text("""SELECT st.id,st.last_name,st.middle_name,st.first_name,st.gender,st.status
        FROM enrollments e JOIN students st ON st.id=e.student_id
        WHERE e.school_id=:s AND e.class_id=:c AND e.academic_year_id=:y AND e.status IN ('VALIDATED','COMPLETED')
        ORDER BY st.last_name, st.middle_name NULLS FIRST, st.first_name"""), self._of(class_id, year_id)).mappings().all()

    def marks(self, class_id, year_id):
        return self.connection.execute(text("""SELECT student_id,course_code,period_code,status,value FROM pedagogy_grades
        WHERE school_id=:s AND class_id=:c AND academic_year_id=:y"""), self._of(class_id, year_id)).mappings()

    def arrivals(self, class_id, year_id):
        return {str(r[0]): r[1] for r in self.connection.execute(text("""SELECT student_id,enrolled_on FROM enrollments WHERE school_id=:s AND class_id=:c AND academic_year_id=:y
    AND status IN ('VALIDATED','COMPLETED')"""), self._of(class_id, year_id))}

    def caught_up(self, class_id, year_id):
        return {(str(r[0]), r[1], r[2]) for r in self.connection.execute(text("""SELECT DISTINCT g.student_id,g.course_code,g.period_code FROM pedagogy_grades g
    JOIN pedagogy_grade_history h ON h.grade_id=g.id AND h.source='RATTRAPAGE' WHERE g.school_id=:s AND g.class_id=:c AND g.academic_year_id=:y"""), self._of(class_id, year_id))}

    def course_teachers(self, class_id):
        return self.connection.execute(text("""SELECT a.course_code,a.membership_id,m.user_id FROM pedagogy_teaching_assignments a
    JOIN school_memberships m ON m.id=a.membership_id WHERE a.class_id=:c"""), {"c": str(class_id)}).mappings().all()
