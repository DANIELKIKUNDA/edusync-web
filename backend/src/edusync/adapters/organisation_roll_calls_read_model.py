"""The calls of several schools in one month, reading side: each school on its own connection, added up by PostgreSQL class by
class. The days off, the two calls a day and the justified absences are read as the school's own report reads them."""
from __future__ import annotations

import logging
from concurrent.futures import ThreadPoolExecutor

from sqlalchemy import text

from edusync.adapters.organisation_figures_read_model import AT_ONCE
from edusync.adapters.postgres_effectifs import PostgresEffectifsRepository
from edusync.adapters.postgres_parent_reminders import school_days
from edusync.modules.attendance.domain.averages import Tally
from edusync.modules.organisations.domain.attendance import ClassCalls, SchoolCalls
from edusync.modules.organisations.domain.figures import NO_LEVEL, NO_YEAR, UNREADABLE, Heading

log = logging.getLogger(__name__)

_CALLS = """WITH held AS (SELECT id,class_id,day FROM attendance_rolls WHERE school_id=:s AND academic_year_id=:y AND day=ANY(CAST(:days AS date[]))),
  made AS (SELECT class_id,count(*)::int AS rolls FROM held GROUP BY class_id),
  marked AS (SELECT h.class_id,count(*)::int AS called,count(*) FILTER (WHERE m.status='ABSENT')::int AS absent,count(*) FILTER (WHERE m.status='LATE')::int AS late,
                    count(DISTINCT (m.student_id,h.day)) FILTER (WHERE m.status='ABSENT' AND NOT EXISTS (SELECT 1 FROM attendance_excuses x WHERE x.school_id=:s AND x.student_id=m.student_id
                      AND x.removed_at IS NULL AND h.day BETWEEN x.starts_on AND x.ends_on))::int AS unjustified
               FROM held h JOIN attendance_marks m ON m.roll_id=h.id GROUP BY h.class_id),
  here AS (SELECT DISTINCT e.class_id FROM enrollments e JOIN students st ON st.id=e.student_id
            WHERE e.school_id=:s AND e.academic_year_id=:y AND e.status IN ('VALIDATED','COMPLETED') AND st.status NOT IN ('ABANDON','TRANSFERRED'))
  SELECT c.id,c.label,upper(s.code) AS section,coalesce(rs.label,s.label) AS section_label,coalesce(rs.sort_order,500) AS section_order,rc.code AS level,rc.label AS level_label,rc.sort_order AS level_order,
         coalesce(d.rolls,0) AS rolls,coalesce(k.called,0) AS called,coalesce(k.absent,0) AS absent,coalesce(k.late,0) AS late,coalesce(k.unjustified,0) AS unjustified
    FROM school_classes c JOIN school_sections s ON s.id=c.section_id LEFT JOIN made d ON d.class_id=c.id LEFT JOIN marked k ON k.class_id=c.id
    LEFT JOIN rdc_reference_sections rs ON rs.code=upper(s.code) LEFT JOIN rdc_reference_classes rc ON rc.code=upper(c.reference_code)
   WHERE c.school_id=:s AND c.academic_year_id=:y AND c.enabled AND (d.rolls>0 OR c.id IN (SELECT class_id FROM here)) ORDER BY section_order,level_order NULLS LAST,c.label"""


class PostgresSchoolRollCalls:
    def __init__(self, tenant_db):
        self.tenant_db = tenant_db

    def of(self, schools, month):
        if not schools:
            return []
        with ThreadPoolExecutor(max_workers=min(AT_ONCE, len(schools))) as together:
            return list(together.map(lambda s: self._one(s, month), schools))

    def _one(self, school, month) -> SchoolCalls:
        try:
            with self.tenant_db.tenant_transaction(school_id=school["id"]) as conn:
                year = PostgresEffectifsRepository(conn).year(school["id"])
                if year is None:
                    return SchoolCalls(school["id"], school["name"], NO_YEAR)
                days = school_days(conn, school["id"], calls=True)
                open_days = days.open_days(month.first, month.last)
                rows = conn.execute(text(_CALLS), {"s": school["id"], "y": year["id"], "days": open_days}).mappings().all()
            return SchoolCalls.read(school["id"], school["name"], year["start_date"], len(open_days), [
                ClassCalls(r["id"], r["label"], Heading(r["section"], r["section_label"], r["section_order"]), Heading(r["level"], r["level_label"], r["level_order"]) if r["level"] else NO_LEVEL,
                           Tally(r["rolls"], r["called"], r["absent"], r["late"]), days.missing_calls(r["section"], month.first, month.last, r["rolls"]), r["unjustified"]) for r in rows])
        except Exception:  # noqa: BLE001 — one school in trouble is said so; the others are still shown
            log.exception("organisation calls: a school could not be read", extra={"school_id": str(school["id"])})
            return SchoolCalls(school["id"], school["name"], UNREADABLE)
