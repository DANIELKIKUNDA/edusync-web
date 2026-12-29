"""Conduct (permis à points) on PostgreSQL (V2 lot 3b): the school's scale, the classes a member reports on, the pupils
present, the facts and adjustments of a period, the alert of a serious fact.

The route decides (who reports, which period, closed or not); only this adapter speaks SQL (architecture of 20/12/2026).
A fact is never deleted: it is cancelled (cancelled_at), with its reason."""
from __future__ import annotations

from sqlalchemy import text

from edusync.adapters.postgres_phone_ring import ring


class PostgresConductDesk:
    def __init__(self, connection):
        self.connection = connection

    def _run(self, sql: str, **params):
        return self.connection.execute(text(sql), params)

    # --- the school's scale ------------------------------------------------------------------------------------------
    def rules(self, school_id):
        return self._run("SELECT code,label,points,grave FROM pedagogy_conduct_rules WHERE school_id=:s AND active ORDER BY sort_order",
                         s=str(school_id)).mappings().all()

    def settings(self, school_id):
        return self._run("SELECT late_rule_code,late_threshold,late_penalty,alert_below FROM pedagogy_conduct_settings WHERE school_id=:s",
                         s=str(school_id)).mappings().first()

    # --- classes and pupils -------------------------------------------------------------------------------------------
    def class_of_year(self, school_id, class_id, year_id):
        return self._run("""SELECT c.id,c.label,s.code AS section_code,rc.structure FROM school_classes c JOIN school_sections s ON s.id=c.section_id
            LEFT JOIN pedagogy_class_links l ON l.class_id=c.id LEFT JOIN ref_classes rc ON rc.code=l.ref_class_code
            WHERE c.id=:c AND c.school_id=:s AND c.academic_year_id=:y""", c=str(class_id), s=str(school_id), y=str(year_id)).mappings().first()

    def teaches_or_titular(self, class_id, membership_id) -> bool:
        return self._run("""SELECT 1 FROM pedagogy_teaching_assignments WHERE class_id=:c AND membership_id=:m
            UNION SELECT 1 FROM pedagogy_class_titulars WHERE class_id=:c AND membership_id=:m""", c=str(class_id), m=str(membership_id)).first() is not None

    def classes(self, school_id, year_id, membership_id):
        return self._run("""SELECT c.id,c.label,s.code AS section_code,s.label AS section_label,
              EXISTS(SELECT 1 FROM pedagogy_teaching_assignments a WHERE a.class_id=c.id AND a.membership_id=:m) AS teaches,
              EXISTS(SELECT 1 FROM pedagogy_class_titulars t WHERE t.class_id=c.id AND t.membership_id=:m) AS titular
            FROM school_classes c JOIN school_sections s ON s.id=c.section_id JOIN pedagogy_class_links l ON l.class_id=c.id
            WHERE c.school_id=:s AND c.academic_year_id=:y AND c.enabled
            ORDER BY s.code, (c.reference_code LIKE 'H%') NULLS LAST, c.reference_code NULLS LAST, c.code""",
                         s=str(school_id), y=str(year_id), m=str(membership_id)).mappings().all()

    def pupils(self, school_id, class_id, year_id):
        return self._run("""SELECT st.id,st.last_name,st.middle_name,st.first_name,CASE WHEN st.deceased THEN 'DECEASED' ELSE st.status END AS status,
              (SELECT max(ev.effective_date) FROM student_status_events ev WHERE ev.school_id=st.school_id AND ev.student_id=st.id
                 AND ev.event_type IN ('ABANDON','TRANSFER')) AS left_on
            FROM enrollments e JOIN students st ON st.id=e.student_id
            WHERE e.school_id=:s AND e.class_id=:c AND e.academic_year_id=:y AND e.status IN ('VALIDATED','COMPLETED')
            ORDER BY (st.status IN ('ABANDON','TRANSFERRED')), st.last_name, st.middle_name NULLS FIRST, st.first_name""",
                         s=str(school_id), c=str(class_id), y=str(year_id)).mappings()

    # --- facts and adjustments ----------------------------------------------------------------------------------------
    def facts(self, school_id, year_id, period: str, student_id=None):
        return self._run("""SELECT id,student_id,rule_code,rule_label,points,grave,note,occurred_on,reported_by,reported_at,origin
            FROM pedagogy_conduct_facts WHERE school_id=:s AND academic_year_id=:y AND period_code=:p AND cancelled_at IS NULL
              AND (CAST(:st AS uuid) IS NULL OR student_id=CAST(:st AS uuid)) ORDER BY reported_at DESC""",
                         s=str(school_id), y=str(year_id), p=period, st=student_id).mappings()

    def adjustments(self, school_id, year_id, period: str) -> dict[str, int]:
        return {str(r[0]): int(r[1]) for r in self._run("""SELECT student_id,sum(points) FROM pedagogy_conduct_adjustments
            WHERE school_id=:s AND academic_year_id=:y AND period_code=:p GROUP BY 1""", s=str(school_id), y=str(year_id), p=period)}

    def record_fact(self, *, school_id, year_id, class_id, student_id, period: str, rule, note, membership_id):
        return self._run("""INSERT INTO pedagogy_conduct_facts(school_id,academic_year_id,class_id,student_id,period_code,rule_code,rule_label,points,grave,note,reported_by)
            VALUES(:s,:y,:c,:st,:p,:r,:l,:pts,:g,:n,:m) RETURNING id""", s=str(school_id), y=str(year_id), c=str(class_id), st=str(student_id), p=period,
                         r=rule.code, l=rule.label, pts=rule.points, g=rule.grave, n=note, m=str(membership_id)).scalar()

    def locked_fact(self, school_id, fact_id):
        return self._run("""SELECT f.id,f.class_id,f.student_id,f.period_code,f.reported_by,f.reported_at,f.cancelled_at,f.rule_label,f.points
            FROM pedagogy_conduct_facts f WHERE f.id=:id AND f.school_id=:s FOR UPDATE""", id=str(fact_id), s=str(school_id)).mappings().first()

    def cancel_fact(self, fact_id, *, membership_id, reason: str) -> None:
        self._run("UPDATE pedagogy_conduct_facts SET cancelled_at=now(), cancelled_by=:m, cancel_reason=:r WHERE id=:id",
                  m=str(membership_id), r=reason, id=str(fact_id))

    def week_by_class(self, school_id):
        """Facts of the last 7 days per class (the discipline director's home)."""
        return self._run("""SELECT c.id, c.label, s.code AS section_code, count(*) AS facts, count(*) FILTER (WHERE f.grave) AS grave,
              count(DISTINCT f.student_id) AS pupils
            FROM pedagogy_conduct_facts f JOIN school_classes c ON c.id=f.class_id JOIN school_sections s ON s.id=c.section_id
            WHERE f.school_id=:s AND f.cancelled_at IS NULL AND f.occurred_on >= CURRENT_DATE - 6
            GROUP BY c.id, c.label, s.code ORDER BY count(*) DESC""", s=str(school_id)).mappings().all()

    def record_adjustment(self, *, school_id, year_id, student_id, period: str, points: int, reason: str, membership_id) -> None:
        self._run("""INSERT INTO pedagogy_conduct_adjustments(school_id,academic_year_id,student_id,period_code,points,reason,adjusted_by)
            VALUES(:s,:y,:st,:p,:pts,:r,:m)""", s=str(school_id), y=str(year_id), st=str(student_id), p=period, pts=points, r=reason, m=str(membership_id))

    # --- alert of a serious fact --------------------------------------------------------------------------------------
    def managers(self, school_id, capability: str, except_membership_id) -> list:
        """Users of the school holding the capability today (an active assignment, within its dates), the reporter apart."""
        return [r[0] for r in self._run("""SELECT DISTINCT m.user_id FROM school_memberships m
            JOIN rbac_assignments a ON a.membership_id=m.id AND a.active AND a.valid_from<=now() AND (a.valid_until IS NULL OR a.valid_until>now())
            JOIN rbac_role_capabilities rc ON rc.role_id=a.role_id AND rc.capability_code=:cap
            WHERE m.school_id=:s AND m.active AND m.id<>:me""", s=str(school_id), cap=capability, me=str(except_membership_id)).all()]

    def notify(self, school_id, user_id, *, title: str, body: str) -> None:
        self._run("""INSERT INTO notifications(school_id,user_id,category,severity,title,body,link_path)
            VALUES(:s,:u,'CONDUITE','WARNING',:t,:b,'/pedagogie')""", s=str(school_id), u=str(user_id), t=title, b=body)
        ring(self.connection, school_id, user_id, title, "/pedagogie")
