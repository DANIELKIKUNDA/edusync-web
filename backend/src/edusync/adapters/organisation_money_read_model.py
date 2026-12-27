"""The money of the schools of an organisation, reading side. Each school on its own connection, with the very charges and the
very cash movements of its own « Pilotage » screen: the promoter and the school can never read two different totals."""
from __future__ import annotations

import logging
from concurrent.futures import ThreadPoolExecutor

from psycopg.rows import dict_row

from edusync.adapters.organisation_figures_read_model import AT_ONCE
from edusync.adapters.postgres_finance_recovery import _SCOPE_SQL, PostgresFinanceRecoveryRepository
from edusync.adapters.postgres_recovery_cash import PostgresCashMovements
from edusync.modules.finance_recovery.domain.pilotage import year_money_start
from edusync.modules.organisations.domain.figures import NO_YEAR, UNREADABLE, Heading
from edusync.modules.organisations.domain.money import ClassMoney, Fees, Received, SchoolMoney, is_due

log = logging.getLogger(__name__)

_CHARGES = f"""WITH {_SCOPE_SQL.format(scope_sql="TRUE")}
  SELECT e.class_id,fc.currency,fc.periodicity='MONTHLY' AS monthly,fc.due_date,sum(fc.effective_net_amount) AS expected,
         sum(fc.paid_amount+fc.outside_cash_amount) AS settled,sum(least(fc.effective_net_amount,fc.paid_amount+fc.outside_cash_amount)) AS covered
    FROM finance_charge_effective fc JOIN scope ON scope.id=fc.enrollment_id JOIN enrollments e ON e.id=fc.enrollment_id AND e.school_id=fc.school_id
   WHERE fc.school_id=%s AND fc.status='ACTIVE' AND fc.effective_net_amount>0 GROUP BY 1,2,3,4"""
_CLASSES = """SELECT c.id,c.label,upper(s.code) AS section_code,coalesce(rs.label,s.label) AS section_label,coalesce(rs.sort_order,500) AS section_order
    FROM school_classes c JOIN school_sections s ON s.id=c.section_id AND s.school_id=c.school_id LEFT JOIN rdc_reference_sections rs ON rs.code=upper(s.code)
   WHERE c.school_id=%s AND c.academic_year_id=%s"""


class PostgresSchoolAccounts:
    def __init__(self, tenant_db):
        self.tenant_db = tenant_db

    def of(self, schools):
        if len(schools) < 2:
            return [self._one(s) for s in schools]
        with ThreadPoolExecutor(max_workers=min(AT_ONCE, len(schools))) as together:
            return list(together.map(self._one, schools))

    def _one(self, school) -> SchoolMoney:
        sid = school["id"]
        try:
            with self.tenant_db.tenant_transaction(school_id=sid) as conn:
                recovery, cash = PostgresFinanceRecoveryRepository(conn), PostgresCashMovements(conn, sid)
                year = recovery.year(sid, None)
                if not year:
                    return SchoolMoney(sid, school["name"], NO_YEAR)
                today = cash.business_day()
                received = [Received(c, r["today"], r["week"], r["month"], r["year"]) for c, r in cash.received(year["id"], today, year_money_start(year, today)).items()]
                return SchoolMoney.read(sid, school["name"], year["label"], self._rooms(recovery, sid, year["id"], today), received)
        except Exception:  # noqa: BLE001 — one school in trouble is said so; the others are still shown
            log.exception("organisation money: a school could not be read", extra={"school_id": str(sid)})
            return SchoolMoney(sid, school["name"], UNREADABLE)

    @staticmethod
    def _rooms(recovery, sid, year_id, today) -> list[ClassMoney]:
        with recovery.whole_school_read(), recovery.conn.cursor(row_factory=dict_row) as c:
            charges = c.execute(_CHARGES, (sid, year_id, sid)).fetchall()
            rooms = c.execute(_CLASSES, (sid, year_id)).fetchall()
        fees: dict = {}
        for r in charges:
            part = Fees.of(r["currency"], r["expected"], r["settled"], r["covered"], due=is_due(monthly=r["monthly"], due_date=r["due_date"], today=today))
            held = fees.setdefault(r["class_id"], {})
            held[part.currency] = held[part.currency] + part if part.currency in held else part
        return [ClassMoney(r["id"], r["label"], Heading(r["section_code"], r["section_label"], r["section_order"]), tuple(fees[r["id"]].values())) for r in rooms if r["id"] in fees]
