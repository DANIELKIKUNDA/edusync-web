"""What the schools of an organisation did in EduSync, reading side: each on its own connection, under its own row-level rules.
No name of a pupil leaves this file."""
from __future__ import annotations

import logging
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

from sqlalchemy import text

from edusync.adapters.organisation_figures_read_model import AT_ONCE
from edusync.adapters.postgres_attendance_watch import PostgresWatchDesk
from edusync.adapters.postgres_effectifs import PostgresEffectifsRepository
from edusync.adapters.postgres_parent_register import FIRST_RESPONSIBLE
from edusync.adapters.postgres_parent_reminders import school_days
from edusync.modules.organisations.domain.figures import NO_PUPILS, NO_YEAR, READ, UNREADABLE
from edusync.modules.organisations.domain.signals import last_school_days
from edusync.modules.organisations.domain.work import Period, PupilFacts, Room, SchoolWork
from edusync.modules.pedagogy.domain.calendar import label
from edusync.modules.pedagogy.domain.honours import without_marks

log = logging.getLogger(__name__)
_HERE = "NOT base.abandoned AND NOT base.transferred AND NOT base.deceased"             # who the home counts as being at school
_FILES = f""" SELECT count(*)::int AS pupils,count(*) FILTER (WHERE coalesce(nullif(btrim(g.phone),''),nullif(btrim(f.phone),'')) IS NOT NULL)::int AS phones,count(*) FILTER (WHERE st.birth_date IS NOT NULL)::int AS births
    FROM base JOIN students st ON st.id=base.student_id LEFT JOIN families f ON f.id=st.family_id AND f.school_id=st.school_id {FIRST_RESPONSIBLE} WHERE {_HERE}"""
_ROOMS = f""" SELECT c.id,s.code AS section,c.reference_code IS NOT NULL AND c.reference_code<>'' AS level,t.class_id IS NOT NULL AS titular,rc.structure,
         ARRAY(SELECT p.column_code FROM pedagogy_proclamations p WHERE p.school_id=:s AND p.class_id=c.id AND p.status='PROCLAIMED') AS columns
    FROM school_classes c JOIN school_sections s ON s.id=c.section_id LEFT JOIN pedagogy_class_titulars t ON t.class_id=c.id
    LEFT JOIN pedagogy_class_links l ON l.class_id=c.id LEFT JOIN ref_classes rc ON rc.code=l.ref_class_code
   WHERE c.school_id=:s AND c.academic_year_id=:y AND c.enabled AND c.id IN (SELECT base.class_id FROM base WHERE {_HERE})"""
_PERIODS = """SELECT k.structure,p.code,p.ends_on FROM pedagogy_calendars k JOIN pedagogy_calendar_periods p ON p.calendar_id=k.id WHERE k.school_id=:s AND k.academic_year_id=:y AND k.status='VALIDATED'"""
_USE = """SELECT (SELECT CAST(max(d.last_seen_at) AT TIME ZONE 'Africa/Lubumbashi' AS date) FROM user_device_sessions d WHERE d.school_id=:s),
         (SELECT count(DISTINCT (r.class_id,r.day)) FROM attendance_rolls r WHERE r.school_id=:s AND r.academic_year_id=:y AND r.moment='ENTRY' AND r.day=ANY(CAST(:days AS date[])))"""
# the last list read out in each class, pupil by pupil: only who was ranked has an answer
_LISTS = """SELECT x->>'student_id' AS pupil,NOT CAST(x->>'success' AS boolean) AS failed
    FROM (SELECT DISTINCT ON (p.class_id) p.snapshot FROM pedagogy_proclamations p WHERE p.school_id=:s AND p.academic_year_id=:y AND p.status='PROCLAIMED' ORDER BY p.class_id,p.proclaimed_at DESC) last
    CROSS JOIN LATERAL jsonb_array_elements(last.snapshot->'results') x WHERE x->>'success' IS NOT NULL AND x->>'percent' IS NOT NULL"""


class PostgresSchoolWorks:
    def __init__(self, tenant_db):
        self.tenant_db = tenant_db

    def of(self, schools, today):
        if not schools:
            return []
        with ThreadPoolExecutor(max_workers=min(AT_ONCE, len(schools))) as together:
            return list(together.map(lambda s: self._one(s, today), schools))

    def _one(self, school, today) -> SchoolWork:
        try:
            with self.tenant_db.tenant_transaction(school_id=school["id"]) as conn:
                return self._read(conn, school, today)
        except Exception:  # noqa: BLE001 — one school in trouble is said so; the others are still shown
            log.exception("organisation work: a school could not be read", extra={"school_id": str(school["id"])})
            return SchoolWork(school["id"], school["name"], UNREADABLE)

    def _read(self, conn, school, today) -> SchoolWork:
        repository = PostgresEffectifsRepository(conn)
        year = repository.year(school["id"])
        if year is None:
            return SchoolWork(school["id"], school["name"], NO_YEAR)

        def run(sql, **params):
            return conn.execute(text(sql), {"s": school["id"], "y": year["id"], **params})

        def here(sql):                                                                   # the same pupils as on the home, to the last one
            return conn.execute(text(repository._base_flags_cte("true") + sql), {"sid": school["id"], "yid": year["id"], "s": school["id"], "y": year["id"]})
        files, days = here(_FILES).mappings().one(), school_days(conn, school["id"], calls=True)
        if not files["pupils"]:
            return SchoolWork(school["id"], school["name"], NO_PUPILS)
        rooms = here(_ROOMS).mappings().all()
        last_use, calls = run(_USE, days=last_school_days(days, today)).one()
        return SchoolWork(school["id"], school["name"], READ, last_use, files["pupils"], files["phones"], files["births"],
                          tuple(Room(r["level"], r["titular"], None if without_marks(r["section"]) else r["structure"], frozenset(r["columns"])) for r in rooms), calls, days,
                          tuple(Period(r["structure"], r["code"], label(r["structure"], r["code"]), r["ends_on"]) for r in run(_PERIODS).mappings()), self._facts(conn, school, run, {str(r[0]) for r in here(f" SELECT base.student_id FROM base WHERE {_HERE}")}, [str(r["id"]) for r in rooms]))

    @staticmethod
    def _facts(conn, school, run, here, class_ids) -> tuple[PupilFacts, ...]:
        """The marks of absence as « Élèves à suivre » reads them in the school, then the last list."""
        desk = PostgresWatchDesk(conn, SimpleNamespace(school_id=school["id"]), None)
        called = {c.student_id: c.days for c in desk.called(class_ids) if c.student_id in here}
        excused = defaultdict(list)
        for pupil, first, last, reason in desk.excuses(list(called)) if called else ():
            excused[pupil].append((first, last, reason))
        failed = {r[0]: r[1] for r in run(_LISTS) if r[0] in here}
        return tuple(PupilFacts(called.get(p, ()), tuple(excused[p]), failed.get(p)) for p in sorted(called.keys() | failed.keys()))
