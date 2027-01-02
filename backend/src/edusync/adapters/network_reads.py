"""The figures of several schools for the question engine: the read models of the organisation's own dashboards, called as they call them.
Ages are counted in the database, class by class: no name and no birthday leaves a school."""
from __future__ import annotations

import logging
from concurrent.futures import ThreadPoolExecutor
from functools import cached_property

from sqlalchemy import text

from edusync.adapters.organisation_figures_read_model import AT_ONCE, PostgresSchoolCounts
from edusync.adapters.organisation_money_read_model import PostgresSchoolAccounts
from edusync.adapters.organisation_read_model import PostgresPortfolio
from edusync.adapters.postgres_effectifs import PostgresEffectifsRepository
from edusync.adapters.postgres_question_training import PostgresNotebookReads
from edusync.modules.organisations.domain.figures import NO_LEVEL, READ, WHY_MISSING
from edusync.modules.organisations.domain.money import MoneySynthesis
from edusync.modules.organisations.domain.policy import HEADCOUNTS, MONEY, MOVEMENTS
from edusync.modules.questions.domain.network import School
from edusync.modules.questions.domain.question import SchoolClass
from edusync.modules.questions.ports.network import AgeCount, Count, Dues
from edusync.shared.infrastructure.school_time import school_now

log = logging.getLogger(__name__)
_GROUP = "{}|{}|{}"


def _group(c) -> SchoolClass:
    """A level of one section and one option: « 3e, Secondaire, Mécanique »."""
    level, option = (c.label if c.level == NO_LEVEL else c.level.label), (c.option.label if c.option.code else "")
    return SchoolClass(_GROUP.format(c.section.code, c.level.code or c.label, c.option.code), level, c.section.code, c.section.label, option, c.option.code)


class _SeveralSchools:
    """`rows`: the schools this person follows, and nothing beyond them."""
    def __init__(self, conn, tenant_db, name, rows):
        self.conn, self.tenant_db, self.name = conn, tenant_db, name
        self.rows = {str(r["id"]): r for r in rows}

    def today(self):
        return school_now().date()

    def sayings(self):
        return PostgresNotebookReads(self.conn).sayings()

    @cached_property
    def _figures(self):
        return {str(s.id): s for s in PostgresSchoolCounts(self.tenant_db).of(list(self.rows.values()))}

    def schools(self):
        place = lambda r: tuple(r[k] or "" for k in ("city", "commune", "province", "educational_province"))      # noqa: E731
        return tuple(School(i, r["name"], place(r), r["status"] == "ACTIVE", tuple({g.id: g for g in map(_group, self._figures[i].classes)}.values())) for i, r in self.rows.items())

    def missing(self):
        return tuple((s.name, WHY_MISSING[s.state]) for s in self._figures.values() if s.state != READ)

    def counts(self, school_id):
        return [Count(_group(c).id, 1, c.active.female, c.active.male, c.active.total, c.enrolled.total, c.abandoned.total, c.transferred.total) for c in self._figures[school_id].classes]

    def ages(self, schools):
        with ThreadPoolExecutor(max_workers=AT_ONCE) as together:
            return dict(zip(schools, together.map(self._ages, schools)))

    def _ages(self, school_id):
        groups = {str(c.id): _group(c).id for c in self._figures[school_id].classes}
        try:
            with self.tenant_db.tenant_transaction(school_id=self.rows[school_id]["id"]) as conn:
                repository = PostgresEffectifsRepository(conn)
                year = repository.year(self.rows[school_id]["id"])
                rows = conn.execute(text(repository._base_flags_cte("true") + """SELECT b.class_id,b.gender,extract(year FROM age(CAST(:today AS date),st.birth_date))::int AS age,count(*)::int AS pupils
                      FROM base b JOIN students st ON st.id=b.student_id WHERE NOT b.abandoned AND NOT b.transferred AND NOT b.deceased GROUP BY 1,2,3"""),
                                    {"sid": self.rows[school_id]["id"], "yid": year["id"], "today": self.today()}).mappings().all() if year else []
        except Exception:  # noqa: BLE001 — named among the missing schools by its figures; the others are still counted
            log.exception("questions: the ages of a school could not be read", extra={"school_id": school_id})
            return ()
        return tuple(AgeCount(groups[str(r["class_id"])], r["gender"], r["age"], r["pupils"]) for r in rows if str(r["class_id"]) in groups)

    def dues(self, schools):
        return {}


class OrganisationReads(_SeveralSchools):
    def __init__(self, conn, tenant_db, actor):
        actor.require(HEADCOUNTS)
        super().__init__(conn, tenant_db, actor.organisation_name, PostgresPortfolio(conn).schools(actor.organisation_id))
        self.actor = actor

    def sees(self, subject):
        return subject in self.actor.sees

    def dues(self, schools):
        open_ = [self.rows[i] for i in schools if MONEY in self.actor.sees_at(self.rows[i]["modules"])]
        money = MoneySynthesis(tuple(PostgresSchoolAccounts(self.tenant_db).of(open_)))
        out = {}
        for line in money.by_school():
            received = {r.currency: {"today": str(r.today), "week": str(r.week), "month": str(r.month), "year": str(r.year)} for r in line.received}
            fees = {f.currency: f for f in line.fees}
            out[line.code] = [Dues(c, str(fees[c].due) if c in fees else "0", str(fees[c].due_settled) if c in fees else "0", received.get(c, {"today": "0", "week": "0", "month": "0", "year": "0"}))
                              for c in dict.fromkeys((*fees, *received))]
        return out


class PlatformReads(_SeveralSchools):
    """Every school of EduSync, for its own team: how many pupils, never who, and never the money of a school."""
    def __init__(self, conn, tenant_db):
        super().__init__(conn, tenant_db, "EduSync", conn.execute(text(
            "SELECT id,name,city,commune,province,educational_province,status FROM schools WHERE status<>'DISABLED' ORDER BY lower(name),id")).mappings().all())

    def sees(self, subject):
        return subject == MOVEMENTS
