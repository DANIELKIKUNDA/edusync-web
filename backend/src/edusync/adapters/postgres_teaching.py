"""Teachers, course assignments, titulars and the conduct scale on PostgreSQL (V2 lot 3a).

The route decides (rights, scope, checks); only this adapter speaks SQL (architecture of 20/12/2026)."""
from __future__ import annotations

from sqlalchemy import text

TEACHERS_SQL = """SELECT m.id AS membership_id, m.user_id,
      (SELECT count(*) FROM pedagogy_teaching_assignments t WHERE t.membership_id=m.id) AS courses,
      (SELECT count(*) FROM pedagogy_class_titulars c WHERE c.membership_id=m.id) AS titular_of
    FROM school_memberships m
    WHERE m.school_id=:s AND m.active AND EXISTS (
      SELECT 1 FROM rbac_assignments a JOIN rbac_roles r ON r.id=a.role_id AND r.status='ACTIVE'
      JOIN rbac_role_capabilities rc ON rc.role_id=a.role_id AND rc.capability_code=:cap
      WHERE a.membership_id=m.id AND a.school_id=m.school_id AND a.active AND a.valid_from<=now() AND (a.valid_until IS NULL OR a.valid_until>now()))
    ORDER BY m.id"""


class PostgresTeachingDesk:
    def __init__(self, connection):
        self.connection = connection

    def _run(self, sql: str, **params):
        return self.connection.execute(text(sql), params)

    # --- reads --------------------------------------------------------------------------------------------------------
    def teachers(self, school_id, capability: str):
        """Active members holding, today, a role that grants the teaching right."""
        return self._run(TEACHERS_SQL, s=str(school_id), cap=capability).mappings().all()

    def classes(self, school_id, year_id, class_id=None):
        return self._run("""SELECT c.id,c.label,c.code,s.code AS section_code,s.label AS section_label,l.ref_class_code,rc.label AS ref_label,
              (SELECT p.id FROM pedagogy_programmes p WHERE p.school_id=c.school_id AND p.academic_year_id=c.academic_year_id
                 AND p.ref_class_code=l.ref_class_code AND p.status='VALIDATED') AS programme_id,
              t.membership_id AS titular_id, tm.user_id AS titular_user
            FROM school_classes c JOIN school_sections s ON s.id=c.section_id
            LEFT JOIN pedagogy_class_links l ON l.class_id=c.id LEFT JOIN ref_classes rc ON rc.code=l.ref_class_code
            LEFT JOIN pedagogy_class_titulars t ON t.class_id=c.id
            LEFT JOIN school_memberships tm ON tm.id=t.membership_id
            WHERE c.school_id=:s AND c.academic_year_id=:y AND c.enabled AND (CAST(:id AS uuid) IS NULL OR c.id=CAST(:id AS uuid))
            ORDER BY s.code, (c.reference_code LIKE 'H%') NULLS LAST, c.reference_code NULLS LAST, c.code""",
                         s=str(school_id), y=str(year_id), id=str(class_id) if class_id else None).mappings().all()

    def courses(self, class_id, programme_id):
        """Courses TAUGHT in the class (l.taught) with their teacher, in bulletin order."""
        return self._run("""SELECT l.course_code,k.label,l.subdomain,l.sort_order,a.membership_id,m.user_id
            FROM pedagogy_programme_lines l JOIN ref_courses k ON k.code=l.course_code
            LEFT JOIN pedagogy_teaching_assignments a ON a.class_id=:c AND a.course_code=l.course_code
            LEFT JOIN school_memberships m ON m.id=a.membership_id
            WHERE l.programme_id=:p AND l.taught ORDER BY l.sort_order""", c=str(class_id), p=str(programme_id)).mappings().all()

    def course_teacher(self, class_id, course: str):
        return self._run("SELECT membership_id FROM pedagogy_teaching_assignments WHERE class_id=:c AND course_code=:k", c=str(class_id), k=course).scalar()

    def my_courses(self, school_id, membership_id, year_id):
        return self._run("""SELECT c.id,c.label,s.code AS section_code,s.label AS section_label,a.course_code,k.label AS course_label,
              (SELECT pl.subdomain FROM pedagogy_class_links lk JOIN pedagogy_programmes p ON p.school_id=c.school_id AND p.academic_year_id=c.academic_year_id
                 AND p.ref_class_code=lk.ref_class_code AND p.status='VALIDATED'
               JOIN pedagogy_programme_lines pl ON pl.programme_id=p.id AND pl.course_code=a.course_code WHERE lk.class_id=c.id) AS subdomain
            FROM pedagogy_teaching_assignments a JOIN school_classes c ON c.id=a.class_id JOIN school_sections s ON s.id=c.section_id
            JOIN ref_courses k ON k.code=a.course_code
            WHERE a.school_id=:s AND a.membership_id=:m AND c.academic_year_id=:y ORDER BY s.code,c.label,k.label""",
                         s=str(school_id), m=str(membership_id), y=str(year_id)).mappings().all()

    def my_titular_classes(self, school_id, membership_id, year_id):
        return self._run("""SELECT c.id,c.label,s.code AS section_code FROM pedagogy_class_titulars t
            JOIN school_classes c ON c.id=t.class_id JOIN school_sections s ON s.id=c.section_id
            WHERE t.school_id=:s AND t.membership_id=:m AND c.academic_year_id=:y ORDER BY c.label""",
                         s=str(school_id), m=str(membership_id), y=str(year_id)).mappings().all()

    def conduct_rules(self, school_id) -> list[dict]:
        return [dict(r) for r in self._run("""SELECT code,label,points,grave,active FROM pedagogy_conduct_rules WHERE school_id=:s
            ORDER BY sort_order, code""", s=str(school_id)).mappings()]

    def conduct_settings(self, school_id):
        return self._run("SELECT late_rule_code,late_threshold,late_penalty,alert_below FROM pedagogy_conduct_settings WHERE school_id=:s",
                         s=str(school_id)).mappings().first()

    # --- writes -------------------------------------------------------------------------------------------------------
    def unassign_course(self, school_id, class_id, course: str) -> None:
        self._run("DELETE FROM pedagogy_teaching_assignments WHERE class_id=:c AND course_code=:k AND school_id=:s", c=str(class_id), k=course, s=str(school_id))

    def assign_course(self, school_id, class_id, course: str, membership_id, user_id, *, replace: bool = True) -> None:
        """replace=False keeps a teacher already there (« un enseignant pour tous les cours encore libres »)."""
        conflict = ("DO UPDATE SET membership_id=EXCLUDED.membership_id, assigned_by=EXCLUDED.assigned_by, assigned_at=now()"
                    if replace else "DO NOTHING")
        self._run("""INSERT INTO pedagogy_teaching_assignments(class_id,course_code,school_id,membership_id,assigned_by)
            VALUES(:c,:k,:s,:m,:u) ON CONFLICT (class_id,course_code) """ + conflict,
                  c=str(class_id), k=course, s=str(school_id), m=str(membership_id), u=str(user_id))

    def remove_titular(self, school_id, class_id) -> None:
        self._run("DELETE FROM pedagogy_class_titulars WHERE class_id=:c AND school_id=:s", c=str(class_id), s=str(school_id))

    def set_titular(self, school_id, class_id, membership_id, user_id) -> None:
        self._run("""INSERT INTO pedagogy_class_titulars(class_id,school_id,membership_id,assigned_by) VALUES(:c,:s,:m,:u)
            ON CONFLICT (class_id) DO UPDATE SET membership_id=EXCLUDED.membership_id, assigned_by=EXCLUDED.assigned_by, assigned_at=now()""",
                  c=str(class_id), s=str(school_id), m=str(membership_id), u=str(user_id))

    def save_rule(self, school_id, *, code: str, label: str, points: int, grave: bool, active: bool, order: int, user_id) -> None:
        self._run("""INSERT INTO pedagogy_conduct_rules(school_id,code,label,points,grave,active,sort_order,updated_by)
            VALUES(:s,:c,:l,:p,:g,:a,:o,:u) ON CONFLICT (school_id,code) DO UPDATE SET label=EXCLUDED.label, points=EXCLUDED.points,
              grave=EXCLUDED.grave, active=EXCLUDED.active, sort_order=EXCLUDED.sort_order, updated_by=EXCLUDED.updated_by, updated_at=now()""",
                  s=str(school_id), c=code, l=label, p=points, g=grave, a=active, o=order, u=str(user_id))

    def deactivate_rules_except(self, school_id, codes: list[str]) -> None:
        self._run("UPDATE pedagogy_conduct_rules SET active=false, updated_at=now() WHERE school_id=:s AND NOT (code = ANY(:codes))",
                  s=str(school_id), codes=codes)

    def save_settings(self, school_id, *, late_code: str, late_threshold: int, late_penalty: int, alert_below: int, user_id) -> None:
        self._run("""INSERT INTO pedagogy_conduct_settings(school_id,late_rule_code,late_threshold,late_penalty,alert_below,updated_by)
            VALUES(:s,:lc,:lt,:lp,:ab,:u) ON CONFLICT (school_id) DO UPDATE SET late_rule_code=EXCLUDED.late_rule_code,
              late_threshold=EXCLUDED.late_threshold, late_penalty=EXCLUDED.late_penalty, alert_below=EXCLUDED.alert_below,
              updated_by=EXCLUDED.updated_by, updated_at=now(), version=pedagogy_conduct_settings.version+1""",
                  s=str(school_id), lc=late_code, lt=late_threshold, lp=late_penalty, ab=alert_below, u=str(user_id))
