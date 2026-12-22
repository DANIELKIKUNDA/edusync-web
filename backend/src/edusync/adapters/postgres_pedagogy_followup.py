"""SQL of followup.py, moved out of the route (architecture of 20/12/2026)."""
from __future__ import annotations

from sqlalchemy import text

MISSING_SQL = """
WITH present AS (
  SELECT e.class_id, count(*) AS n FROM enrollments e JOIN students st ON st.id=e.student_id
  WHERE e.school_id=:s AND e.academic_year_id=:y AND e.status IN ('VALIDATED','COMPLETED') AND st.status NOT IN ('ABANDON','TRANSFERRED')
  GROUP BY e.class_id),
graded AS (
  SELECT g.class_id, g.course_code, count(*) AS n FROM pedagogy_grades g JOIN students st ON st.id=g.student_id
  WHERE g.school_id=:s AND g.academic_year_id=:y AND g.period_code=:p AND g.status IS NOT NULL AND st.status NOT IN ('ABANDON','TRANSFERRED')
  GROUP BY g.class_id, g.course_code)
SELECT a.membership_id, m.user_id, c.id AS class_id, c.label AS class_label, a.course_code, k.label AS course_label,
       coalesce(pr.n,0) AS pupils, coalesce(gr.n,0) AS graded, l.has_exam,
       l.max_p1,l.max_p2,l.max_ex1,l.max_p3,l.max_p4,l.max_ex2,l.max_p5,l.max_p6,l.max_ex3
FROM pedagogy_teaching_assignments a
JOIN school_memberships m ON m.id=a.membership_id AND m.active
JOIN school_classes c ON c.id=a.class_id AND c.academic_year_id=:y
JOIN pedagogy_class_links lk ON lk.class_id=c.id JOIN ref_classes rc ON rc.code=lk.ref_class_code AND rc.structure=:t
JOIN pedagogy_programmes p ON p.school_id=c.school_id AND p.academic_year_id=c.academic_year_id AND p.ref_class_code=lk.ref_class_code AND p.status='VALIDATED'
JOIN pedagogy_programme_lines l ON l.programme_id=p.id AND l.course_code=a.course_code AND l.taught
JOIN ref_courses k ON k.code=a.course_code
LEFT JOIN present pr ON pr.class_id=c.id
LEFT JOIN graded gr ON gr.class_id=c.id AND gr.course_code=a.course_code
WHERE a.school_id=:s
ORDER BY c.label, l.sort_order"""


class PostgresFollowupDesk:
    def __init__(self, connection):
        self.connection = connection

    def missing_cells(self, params):
        return self.connection.execute(text(MISSING_SQL), params).mappings()

    def already_sent(self, params):
        return self.connection.execute(text("""SELECT 1 FROM notifications WHERE school_id=:s AND user_id=:u AND category='PEDAGOGIE' AND title=:t AND body=:b
                AND created_at > now() - interval '1 day' LIMIT 1"""), params).first()

    def notify(self, params):
        return self.connection.execute(text("""INSERT INTO notifications(school_id,user_id,category,severity,title,body,link_path)
            VALUES(:s,:u,'PEDAGOGIE','INFO',:t,:b,'/pedagogie')"""), params)

    def active_year_id(self, params):
        return self.connection.execute(text("SELECT id FROM academic_years WHERE school_id=:s AND status='ACTIVE'"), params).scalar()

    def period_ends(self, params):
        return self.connection.execute(text("""SELECT k.structure,p.code,p.ends_on FROM pedagogy_calendars k JOIN pedagogy_calendar_periods p ON p.calendar_id=k.id
        WHERE k.school_id=:s AND k.academic_year_id=:y AND k.status='VALIDATED' AND p.entry_closed_at IS NULL
          AND p.ends_on BETWEEN :d AND :d2"""), params).mappings().all()
