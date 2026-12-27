"""How the schools of an organisation live, reading side: last use, calls, absences, cash desks, proclaimed results. Each school
on its own connection, under its own row-level rules. Figures only: no pupil is ever read by name."""
from __future__ import annotations

import logging
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

from sqlalchemy import text

from edusync.adapters.organisation_figures_read_model import AT_ONCE
from edusync.adapters.postgres_parent_reminders import school_days
from edusync.modules.organisations.domain.signals import ClassResult, SchoolLife, last_school_days
from edusync.modules.pedagogy.domain.results import LABELS

log = logging.getLogger(__name__)

_LIFE = """WITH y AS (SELECT id FROM academic_years WHERE school_id=:s AND status='ACTIVE')
  SELECT (SELECT CAST(max(d.last_seen_at) AT TIME ZONE 'Africa/Lubumbashi' AS date) FROM user_device_sessions d WHERE d.school_id=:s) AS last_use,
         (SELECT count(DISTINCT (r.class_id,r.day)) FROM attendance_rolls r JOIN y ON y.id=r.academic_year_id WHERE r.school_id=:s AND r.moment='ENTRY' AND r.day=ANY(CAST(:days AS date[]))) AS calls,
         EXISTS(SELECT 1 FROM attendance_rolls r JOIN y ON y.id=r.academic_year_id WHERE r.school_id=:s) AS ever_called,
         (SELECT count(*) FROM finance_payments p WHERE p.school_id=:s AND p.created_at>=CAST(:week AS date)) AS receipts,
         (SELECT count(*) FROM finance_payment_reversals v WHERE v.school_id=:s AND v.business_date>=:week) AS cancelled,
         (SELECT min(coalesce(c.business_date,CAST(c.opened_at AT TIME ZONE 'Africa/Lubumbashi' AS date))) FROM finance_cash_sessions c WHERE c.school_id=:s AND c.status='OPEN') AS desk_open_since"""
_MARKS = """SELECT count(*) AS marks,count(*) FILTER (WHERE m.status='ABSENT') AS absent FROM attendance_marks m JOIN attendance_rolls r ON r.id=m.roll_id
             JOIN academic_years y ON y.id=r.academic_year_id AND y.status='ACTIVE' WHERE r.school_id=:s AND r.moment='ENTRY' AND r.day>=:month"""
# the latest list read out in each class: the comparison is made on what was proclaimed, never on marks still moving
_RESULTS = """SELECT DISTINCT ON (p.class_id) coalesce(rc.code,'') AS level,coalesce(rc.label,'') AS level_label,p.column_code,p.classified,
                     coalesce(CAST(p.snapshot->'statistics'->'reussite'->>'T' AS integer),0) AS passed
                FROM pedagogy_proclamations p JOIN academic_years y ON y.id=p.academic_year_id AND y.status='ACTIVE' JOIN school_classes c ON c.id=p.class_id
                LEFT JOIN rdc_reference_classes rc ON rc.code=upper(c.reference_code)
               WHERE p.school_id=:s AND p.status='PROCLAIMED' ORDER BY p.class_id,p.proclaimed_at DESC"""


class PostgresSchoolLives:
    def __init__(self, tenant_db):
        self.tenant_db = tenant_db

    def of(self, schools, today):
        if not schools:
            return []
        with ThreadPoolExecutor(max_workers=min(AT_ONCE, len(schools))) as together:
            return list(together.map(lambda s: self._one(s, today), schools))

    def _one(self, school, today) -> SchoolLife | None:
        try:
            with self.tenant_db.tenant_transaction(school_id=school["id"]) as conn:
                def run(sql, **params):
                    return conn.execute(text(sql), {"s": school["id"], **params}).mappings()
                days = school_days(conn, school["id"], calls=True)
                life = run(_LIFE, days=last_school_days(days, today), week=today - timedelta(days=6)).one()
                marks = run(_MARKS, month=today - timedelta(days=30)).one()
                results = tuple(ClassResult(r["level"], r["level_label"], r["column_code"], LABELS[r["column_code"]], r["classified"], r["passed"]) for r in run(_RESULTS))
            return SchoolLife(life["last_use"], days, life["calls"], life["ever_called"], marks["marks"], marks["absent"], life["receipts"], life["cancelled"], life["desk_open_since"], results)
        except Exception:  # noqa: BLE001 — nothing is said of a school that could not be read; the others are still looked at
            log.exception("organisation watch: a school could not be read", extra={"school_id": str(school["id"])})
            return None
