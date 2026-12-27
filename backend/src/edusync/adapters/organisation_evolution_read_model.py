"""Two school years of the schools of an organisation, reading side: each school on its own connection, under its own row-level
rules, with the same definition of a dropout as its own « Effectifs » screen."""
from __future__ import annotations

import logging
from concurrent.futures import ThreadPoolExecutor

from sqlalchemy import text

from edusync.adapters.organisation_figures_read_model import AT_ONCE
from edusync.adapters.pedagogy_honours_read_model import PostgresHonoursReader
from edusync.adapters.postgres_effectifs import PostgresEffectifsRepository
from edusync.modules.effectifs.domain.models import FGT
from edusync.modules.organisations.domain.evolution import LevelCount, SchoolYear
from edusync.modules.organisations.domain.figures import NO_LEVEL, Heading

log = logging.getLogger(__name__)
_STILL = "NOT abandoned AND NOT transferred AND NOT deceased AND NOT gone"


class PostgresYearBook:
    def __init__(self, connection, school_id):
        self.connection, self.school_id = connection, school_id
        self.honours = PostgresHonoursReader(connection, school_id)

    def years(self):
        rows = self.connection.execute(text("SELECT id,label,start_date,end_date,status FROM academic_years WHERE school_id=:s AND status<>'PREPARED'"), {"s": self.school_id}).mappings().all()
        every = [(r["status"], SchoolYear(r["id"], r["label"], r["start_date"], r["end_date"])) for r in rows]
        return next((y for status, y in every if status == "ACTIVE"), None), [y for _status, y in every]

    def levels(self, year_id, *, other, until):
        rows = self.connection.execute(text(PostgresEffectifsRepository(self.connection)._base_flags_cte("true") + f""", seen AS (
              SELECT base.*,EXISTS(SELECT 1 FROM enrollments o WHERE o.school_id=:sid AND o.student_id=base.student_id AND o.academic_year_id=:other AND o.status<>'CANCELLED') AS in_both,
                     EXISTS(SELECT 1 FROM students d WHERE d.id=base.student_id AND d.school_id=:sid AND d.deceased) AND NOT EXISTS(SELECT 1 FROM enrollments o
                            WHERE o.school_id=:sid AND o.student_id=base.student_id AND o.academic_year_id=:other AND o.status<>'CANCELLED') AS gone,
                     abandoned AND EXISTS(SELECT 1 FROM student_status_events ev WHERE ev.school_id=:sid AND ev.student_id=base.student_id AND ev.event_type='ABANDON' AND ev.cause IS NULL
                            AND ev.effective_date BETWEEN base.start_date AND :until) AS left_by_day
                FROM base)
            SELECT seen.section_code,coalesce(rs.label,seen.section_label) section_label,coalesce(rs.sort_order,500) section_order,rc.code level_code,rc.label level_label,rc.sort_order level_order,
                   count(*) FILTER (WHERE gender='F')::int f,count(*) FILTER (WHERE gender='M')::int m,count(*)::int t,count(*) FILTER (WHERE left_by_day)::int left_by_day,
                   count(*) FILTER (WHERE abandoned)::int left_all,count(*) FILTER (WHERE {_STILL})::int still,count(*) FILTER (WHERE in_both)::int in_both,
                   count(*) FILTER (WHERE in_both AND {_STILL})::int still_in_both
              FROM seen LEFT JOIN rdc_reference_sections rs ON rs.code=upper(seen.section_code) LEFT JOIN rdc_reference_classes rc ON rc.code=upper(seen.reference_code)
             GROUP BY 1,2,3,4,5,6"""), {"sid": self.school_id, "yid": year_id, "other": other, "until": until}).mappings()
        return [LevelCount(Heading(r["section_code"].upper(), r["section_label"], r["section_order"]), Heading(r["level_code"], r["level_label"], r["level_order"]) if r["level_code"] else NO_LEVEL,
                           FGT(r["f"], r["m"], r["t"]), r["left_by_day"], r["left_all"], r["still"], r["in_both"], r["still_in_both"]) for r in rows]


class PostgresSchoolYears:
    def __init__(self, tenant_db):
        self.tenant_db = tenant_db

    def each(self, schools, read, unreadable):
        if not schools:
            return []
        with ThreadPoolExecutor(max_workers=min(AT_ONCE, len(schools))) as together:
            return list(together.map(lambda s: self._one(s, read, unreadable), schools))

    def _one(self, school, read, unreadable):
        try:
            with self.tenant_db.tenant_transaction(school_id=school["id"]) as conn:
                return read(school, PostgresYearBook(conn, school["id"]))
        except Exception:  # noqa: BLE001 — one school in trouble is said so; the others are still shown
            log.exception("organisation evolution: a school could not be read", extra={"school_id": str(school["id"])})
            return unreadable(school)
