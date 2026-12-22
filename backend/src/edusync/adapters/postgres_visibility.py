"""SQL of router.py, moved out of the route (architecture of 20/12/2026)."""
from __future__ import annotations

from sqlalchemy import text



class PostgresVisibilityDesk:
    def __init__(self, connection):
        self.connection = connection

    def insert_school_visibility_policies(self, params):
        return self.connection.execute(text("""INSERT INTO school_visibility_policies(school_id,audience,level,updated_by_user_id) VALUES(:s,:a,:l,:u)
                ON CONFLICT (school_id,audience) DO UPDATE SET level=EXCLUDED.level, updated_by_user_id=EXCLUDED.updated_by_user_id, updated_at=now()"""), params)

    def select_academic_years(self, params):
        return self.connection.execute(text("SELECT id FROM academic_years WHERE school_id=:s AND status='ACTIVE' ORDER BY start_date DESC LIMIT 1"), params).scalar()

    def select_base(self, params, *, repo):
        return self.connection.execute(text(repo._base_flags_cte("e.class_id = ANY(CAST(:ids AS uuid[]))") + """
            SELECT b.class_id, min(b.class_label) label, min(b.section_label) section_label,
              count(*) FILTER (WHERE NOT abandoned AND NOT transferred)::int active,
              count(*) FILTER (WHERE NOT abandoned AND NOT transferred AND gender='F')::int active_f,
              count(*) FILTER (WHERE NOT abandoned AND NOT transferred AND gender='M')::int active_m,
              count(*) FILTER (WHERE abandoned)::int abandoned, count(*) FILTER (WHERE transferred)::int transferred,
              count(*) FILTER (WHERE e2.enrolled_on >= date_trunc('month', CURRENT_DATE))::int arrived_this_month
            FROM base b JOIN enrollments e2 ON e2.id=b.enrollment_id GROUP BY b.class_id ORDER BY min(b.section_label), min(b.class_label)"""), params).mappings().all()

    def select_school_classes(self, params):
        return self.connection.execute(text("""SELECT c.id,c.label,s.label AS section_label FROM school_classes c JOIN school_sections s ON s.id=c.section_id
            WHERE c.school_id=:s AND c.id = ANY(:ids) ORDER BY s.label, c.label"""), params).mappings().all()
