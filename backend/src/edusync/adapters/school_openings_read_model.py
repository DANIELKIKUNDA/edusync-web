"""The requests for a school, read for the platform."""
from __future__ import annotations

from sqlalchemy import text

from edusync.adapters.postgres_platform_health_alerts import PostgresOnCallDirectory


class PostgresOpeningDirectory:
    def __init__(self, connection):
        self.connection = connection

    def page(self, status, limit):
        """With what the person who decides must know: is this name already a school, is this address already an account?"""
        return self.connection.execute(text("""
            SELECT o.id::text AS id, o.reference, o.school_name, o.province, o.city, o.person_name, o.person_function, o.phone, o.email,
                   o.finance, o.pedagogy, o.parents, o.status, o.refused_reason, o.school_id::text AS school_id, s.code AS school_code,
                   o.created_at, o.decided_at, d.full_name AS decided_by,
                   EXISTS (SELECT 1 FROM users u WHERE lower(u.email)=lower(o.email)) AS known_account,
                   o.status='WAITING' AND EXISTS (SELECT 1 FROM schools x WHERE lower(x.name)=lower(o.school_name)) AS known_name
              FROM school_opening_requests o LEFT JOIN schools s ON s.id=o.school_id LEFT JOIN users d ON d.id=o.decided_by
             WHERE o.status=:st ORDER BY CASE WHEN o.status='WAITING' THEN o.created_at END, o.decided_at DESC LIMIT :n"""), {"st": status, "n": limit}).mappings().all()

    def waiting(self):
        return int(self.connection.execute(text("SELECT count(*) FROM school_opening_requests WHERE status='WAITING'")).scalar_one())

    def told(self, person):
        return any(str(m.user_id) == str(person) for m in PostgresOnCallDirectory(self.connection).managers())
