"""The pupils of one school, read for its organisation on the school's own connection. Who left is told by the school's own
« Effectifs » query; the file of a pupil is the one his parents read."""
from __future__ import annotations

from contextlib import contextmanager
from datetime import date
from uuid import UUID

from sqlalchemy import text

from edusync.adapters.organisation_read_model import _like
from edusync.adapters.postgres_child_file import PostgresChildFile
from edusync.adapters.postgres_effectifs import PostgresEffectifsRepository
from edusync.modules.organisations.domain.pupils import Guardian, Pupil

_NAME = "concat_ws(' ',p.last_name,p.middle_name,p.first_name)"
_ROLES = {"PERE": "Père", "MERE": "Mère", "TUTEUR": "Tuteur", "AUTRE": "Autre responsable"}


class PostgresSchoolDoors:
    def __init__(self, tenant_db, today: date):
        self.tenant_db, self.today = tenant_db, today

    @contextmanager
    def enter(self, school_id: UUID):
        with self.tenant_db.tenant_transaction(school_id=school_id) as conn:
            yield PostgresSchoolPupils(conn, school_id, self.today)


class PostgresSchoolPupils:
    def __init__(self, conn, school_id: UUID, today: date):
        self.conn, self.school_id, self.today = conn, school_id, today

    def of_class(self, class_id):
        return self._read("e.class_id=:c", c=class_id)

    def named(self, words, limit):
        return self._read("(concat_ws(' ',s.last_name,s.middle_name,s.first_name) ILIKE :q OR s.matricule ILIKE :q)", limit, q=_like(words))

    def one(self, student_id):
        return next(iter(self._read("e.student_id=:p", p=student_id)), None)

    def guardians(self, student_id):
        return [Guardian(r["full_name"], _ROLES[r["role"]], r["phone"], r["is_primary"]) for r in self.conn.execute(text("""
            SELECT g.full_name,g.phone,f.role,f.is_primary FROM students p JOIN family_guardians f ON f.family_id=p.family_id AND f.school_id=p.school_id AND f.active
              JOIN guardians g ON g.id=f.guardian_id AND g.school_id=f.school_id WHERE p.school_id=:s AND p.id=:p ORDER BY f.is_primary DESC,g.full_name"""),
            {"s": self.school_id, "p": student_id}).mappings()]

    def file(self, pupil):
        return PostgresChildFile(self.conn, self.school_id, pupil.id, pupil.class_id, self.today)

    def _read(self, where: str, limit: int | None = None, **params) -> list[Pupil]:
        repository = PostgresEffectifsRepository(self.conn)
        year = repository.year(self.school_id)
        if not year:
            return []
        rows = self.conn.execute(text(repository._base_flags_cte(where) + f"""
            SELECT p.id,{_NAME} AS name,p.matricule,p.gender,base.class_id,base.class_label,base.abandoned,base.transferred,base.deceased,e.status='VALIDATED' AS validated
              FROM base JOIN students p ON p.id=base.student_id JOIN enrollments e ON e.id=base.enrollment_id ORDER BY name,p.id LIMIT :n"""),
            {"sid": self.school_id, "yid": year["id"], "n": limit, **params}).mappings()
        return [Pupil(**r) for r in rows]
