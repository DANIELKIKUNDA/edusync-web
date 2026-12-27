"""« Qui voit quoi dans mon école » on PostgreSQL: the policy kept, the classes shown, and the parts put together."""
from __future__ import annotations

from sqlalchemy import text

from edusync.adapters.postgres_effectifs import PostgresEffectifsRepository
from edusync.adapters.postgres_school_modules import PostgresSchoolModules
from edusync.adapters.postgres_visibility_read_model import PostgresVisibilityReadModel
from edusync.modules.visibility.application.access import PersonalAccess


class PostgresPolicyStore(PostgresVisibilityReadModel):
    def set_level(self, school_id, audience, level, user_id):
        self.connection.execute(text("""INSERT INTO school_visibility_policies(school_id,audience,level,updated_by_user_id) VALUES(:s,:a,:l,:u)
                ON CONFLICT (school_id,audience) DO UPDATE SET level=EXCLUDED.level, updated_by_user_id=EXCLUDED.updated_by_user_id, updated_at=now()"""),
                                {"s": str(school_id), "a": audience, "l": level, "u": str(user_id)})


class PostgresClassReader:
    def __init__(self, connection):
        self.connection = connection

    def headcounts(self, school_id, class_ids):
        year = self.connection.execute(text("SELECT id FROM academic_years WHERE school_id=:s AND status='ACTIVE' ORDER BY start_date DESC LIMIT 1"),
                                       {"s": str(school_id)}).scalar()
        if year is None:
            return []
        flags = PostgresEffectifsRepository(self.connection)._base_flags_cte("e.class_id = ANY(CAST(:ids AS uuid[]))")
        return [dict(r) for r in self.connection.execute(text(flags + """
            SELECT b.class_id, min(b.class_label) label, min(b.section_label) section_label,
              count(*) FILTER (WHERE NOT abandoned AND NOT transferred AND NOT deceased)::int active,
              count(*) FILTER (WHERE NOT abandoned AND NOT transferred AND NOT deceased AND gender='F')::int active_f,
              count(*) FILTER (WHERE NOT abandoned AND NOT transferred AND NOT deceased AND gender='M')::int active_m,
              count(*) FILTER (WHERE abandoned)::int abandoned, count(*) FILTER (WHERE deceased)::int deceased, count(*) FILTER (WHERE transferred)::int transferred,
              count(*) FILTER (WHERE e2.enrolled_on >= date_trunc('month', CURRENT_DATE))::int arrived_this_month
            FROM base b JOIN enrollments e2 ON e2.id=b.enrollment_id GROUP BY b.class_id ORDER BY min(b.section_label), min(b.class_label)"""), {"sid": str(school_id), "yid": str(year), "ids": list(class_ids)}).mappings()]

    def names(self, school_id, class_ids):
        return self.connection.execute(text("""SELECT c.id,c.label,s.label AS section_label FROM school_classes c JOIN school_sections s ON s.id=c.section_id
            WHERE c.school_id=:s AND c.id = ANY(:ids) ORDER BY s.label, c.label"""), {"s": str(school_id), "ids": list(class_ids)}).mappings().all()


def personal_access(conn) -> PersonalAccess:
    return PersonalAccess(PostgresSchoolModules(conn), PostgresVisibilityReadModel(conn))


def narrow(conn, school_id, user_id, permissions, scopes=None, active_role=None):
    """The rights of a person once the school's choices are applied; read at every request."""
    return personal_access(conn).narrow(school_id, user_id, permissions, scopes, active_role)
