"""Grade entry on PostgreSQL (V2 lot 3b): the class and its programme line, who teaches it, the pupils in register order,
their marks with history, the directors' follow-up and the « fiche des points ».

The route decides (who may enter, which period, conflicts); only this adapter speaks SQL (architecture of 20/12/2026).
Column names come from fixed constants: no user value is ever formatted into a statement."""
from __future__ import annotations

from sqlalchemy import text

PERIOD_COLUMNS = "l.max_p1,l.max_p2,l.max_ex1,l.max_p3,l.max_p4,l.max_ex2,l.max_p5,l.max_p6,l.max_ex3"
SQL_MARKED = """SELECT DISTINCT g.student_id FROM pedagogy_grades g WHERE g.school_id=:s AND g.class_id=:c AND g.period_code=:p
    AND g.status='NOTE' AND NOT EXISTS (SELECT 1 FROM pedagogy_grade_history h WHERE h.grade_id=g.id AND h.source='RATTRAPAGE')"""


class PostgresGradeDesk:
    def __init__(self, connection):
        self.connection = connection

    def _run(self, sql: str, **params):
        return self.connection.execute(text(sql), params)

    # --- the class, its course and who teaches it -----------------------------------------------------------------------
    def class_of_year(self, school_id, class_id, year_id):
        return self._run("""SELECT c.id,c.label,s.code AS section_code,rc.structure,l.ref_class_code,
              (SELECT p.id FROM pedagogy_programmes p WHERE p.school_id=c.school_id AND p.academic_year_id=c.academic_year_id
                 AND p.ref_class_code=l.ref_class_code AND p.status='VALIDATED') AS programme_id
            FROM school_classes c JOIN school_sections s ON s.id=c.section_id
            LEFT JOIN pedagogy_class_links l ON l.class_id=c.id LEFT JOIN ref_classes rc ON rc.code=l.ref_class_code
            WHERE c.id=:c AND c.school_id=:s AND c.academic_year_id=:y""", c=str(class_id), s=str(school_id), y=str(year_id)).mappings().first()

    def taught_line(self, programme_id, course: str):
        """The course line of the programme — only a course TAUGHT in this class (l.taught) takes marks."""
        return self._run("SELECT l.course_code,k.label,l.has_exam," + PERIOD_COLUMNS + """ FROM pedagogy_programme_lines l
            JOIN ref_courses k ON k.code=l.course_code WHERE l.programme_id=:p AND l.course_code=:k AND l.taught""",
                         p=str(programme_id), k=course).mappings().first()

    def teaches(self, class_id, course: str, membership_id) -> bool:
        return self._run("SELECT 1 FROM pedagogy_teaching_assignments WHERE class_id=:c AND course_code=:k AND membership_id=:m",
                         c=str(class_id), k=course, m=str(membership_id)).first() is not None

    def is_titular(self, class_id, membership_id) -> bool:
        return self._run("SELECT 1 FROM pedagogy_class_titulars WHERE class_id=:c AND membership_id=:m", c=str(class_id), m=str(membership_id)).first() is not None

    def teaches_anything(self, school_id, membership_id) -> bool:
        return self._run("SELECT 1 FROM pedagogy_teaching_assignments WHERE school_id=:s AND membership_id=:m LIMIT 1",
                         s=str(school_id), m=str(membership_id)).first() is not None

    # --- pupils and marks ---------------------------------------------------------------------------------------------
    def arrivals(self, school_id, class_id, year_id) -> dict[str, object]:
        return {str(r[0]): r[1] for r in self._run("""SELECT student_id,enrolled_on FROM enrollments
            WHERE school_id=:s AND class_id=:c AND academic_year_id=:y AND status IN ('VALIDATED','COMPLETED')""",
            s=str(school_id), c=str(class_id), y=str(year_id))}

    def marked(self, school_id, class_id, period: str) -> set[str]:
        return {str(r[0]) for r in self._run(SQL_MARKED, s=str(school_id), c=str(class_id), p=period)}

    def pupils(self, school_id, class_id, year_id):
        """Register order; a pupil who left (abandon, transfer) at the END."""
        return self._run("""SELECT st.id,st.last_name,st.middle_name,st.first_name,CASE WHEN st.deceased THEN 'DECEASED' ELSE st.status END AS status,
              (SELECT max(ev.effective_date) FROM student_status_events ev WHERE ev.school_id=st.school_id AND ev.student_id=st.id
                 AND ev.event_type IN ('ABANDON','TRANSFER')) AS left_on
            FROM enrollments e JOIN students st ON st.id=e.student_id
            WHERE e.school_id=:s AND e.class_id=:c AND e.academic_year_id=:y AND e.status IN ('VALIDATED','COMPLETED')
            ORDER BY (st.status IN ('ABANDON','TRANSFERRED')), st.last_name, st.middle_name NULLS FIRST, st.first_name""",
            s=str(school_id), c=str(class_id), y=str(year_id)).mappings()

    def marks(self, school_id, class_id, course: str, period: str):
        return self._run("""SELECT id,student_id,status,value,version FROM pedagogy_grades
            WHERE school_id=:s AND class_id=:c AND course_code=:k AND period_code=:p""", s=str(school_id), c=str(class_id), k=course, p=period).mappings()

    def locked_mark(self, class_id, student_id, course: str, period: str):
        return self._run("""SELECT id,status,value,version FROM pedagogy_grades WHERE class_id=:c AND student_id=:st AND course_code=:k
            AND period_code=:p FOR UPDATE""", c=str(class_id), st=str(student_id), k=course, p=period).mappings().first()

    def course_marks(self, school_id, class_id, course: str):
        return self._run("""SELECT student_id,period_code,status,value FROM pedagogy_grades
            WHERE school_id=:s AND class_id=:c AND course_code=:k""", s=str(school_id), c=str(class_id), k=course).mappings().all()

    def insert_mark(self, *, school_id, year_id, class_id, student_id, course: str, period: str, status, value, maximum: int, membership_id):
        return self._run("""INSERT INTO pedagogy_grades(school_id,academic_year_id,class_id,student_id,course_code,period_code,status,value,max_value,entered_by)
            VALUES(:s,:y,:c,:st,:k,:p,:status,:v,:mx,:m) RETURNING id,status,value,version""",
            s=str(school_id), y=str(year_id), c=str(class_id), st=student_id, k=course, p=period, status=status, v=value, mx=maximum,
            m=str(membership_id)).mappings().one()

    def update_mark(self, grade_id, *, status, value, maximum: int, membership_id):
        return self._run("""UPDATE pedagogy_grades SET status=:status, value=:v, max_value=:mx, entered_by=:m, entered_at=now(), version=version+1
            WHERE id=:id RETURNING id,status,value,version""", status=status, v=value, mx=maximum, m=str(membership_id), id=str(grade_id)).mappings().one()

    def trace(self, *, school_id, grade_id, old_status, old_value, new_status, new_value, membership_id, source: str) -> None:
        self._run("""INSERT INTO pedagogy_grade_history(school_id,grade_id,old_status,old_value,new_status,new_value,changed_by,source)
            VALUES(:s,:g,:os,:ov,:ns,:nv,:m,:src)""", s=str(school_id), g=str(grade_id), os=old_status, ov=old_value, ns=new_status, nv=new_value,
                  m=str(membership_id), src=source)

    # --- directors' follow-up and the points sheet --------------------------------------------------------------------
    def progress_rows(self, school_id, year_id):
        """Every taught course of every enabled class with a programme in service, and its pupils still present
        (st.status NOT IN ('ABANDON','TRANSFERRED'))."""
        return self._run("""SELECT c.id,c.label,s.code AS section_code,s.label AS section_label,rc.structure,
              l.course_code,k.label AS course_label,
              (SELECT count(*) FROM enrollments e JOIN students st ON st.id=e.student_id WHERE e.school_id=c.school_id AND e.class_id=c.id
                 AND e.academic_year_id=c.academic_year_id AND e.status IN ('VALIDATED','COMPLETED') AND st.status NOT IN ('ABANDON','TRANSFERRED')) AS pupils
            FROM school_classes c JOIN school_sections s ON s.id=c.section_id
            JOIN pedagogy_class_links lk ON lk.class_id=c.id JOIN ref_classes rc ON rc.code=lk.ref_class_code
            JOIN pedagogy_programmes p ON p.school_id=c.school_id AND p.academic_year_id=c.academic_year_id AND p.ref_class_code=lk.ref_class_code AND p.status='VALIDATED'
            JOIN pedagogy_programme_lines l ON l.programme_id=p.id AND l.taught JOIN ref_courses k ON k.code=l.course_code
            WHERE c.school_id=:s AND c.academic_year_id=:y AND c.enabled
            ORDER BY s.code, c.label, l.sort_order""", s=str(school_id), y=str(year_id)).mappings().all()

    def progress_counts(self, school_id, year_id) -> dict:
        return {(str(r[0]), r[1], r[2]): r[3] for r in self._run("""SELECT g.class_id,g.course_code,g.period_code,count(*) FROM pedagogy_grades g
            JOIN students st ON st.id=g.student_id
            WHERE g.school_id=:s AND g.academic_year_id=:y AND g.status IS NOT NULL AND st.status NOT IN ('ABANDON','TRANSFERRED')
            GROUP BY 1,2,3""", s=str(school_id), y=str(year_id))}

    def sheet_people(self, class_id, course: str):
        return self._run("""SELECT 'PROF' AS role, m.user_id FROM pedagogy_teaching_assignments a JOIN school_memberships m ON m.id=a.membership_id
              WHERE a.class_id=:c AND a.course_code=:k
            UNION ALL SELECT 'TITULAIRE', m.user_id FROM pedagogy_class_titulars t JOIN school_memberships m ON m.id=t.membership_id
              WHERE t.class_id=:c""", c=str(class_id), k=course).mappings().all()

    def ref_section(self, ref_class_code):
        return self._run("SELECT section_code FROM ref_classes WHERE code=:r", r=ref_class_code).scalar_one_or_none()

    def classes_of_sections(self, school_id, sections: list[str]) -> set[str]:
        return {str(r[0]) for r in self._run("""SELECT c.id FROM school_classes c JOIN school_sections s ON s.id=c.section_id
            WHERE c.school_id=:s AND upper(s.code) = ANY(:secs)""", s=str(school_id), secs=sections)}
