"""What is read in PostgreSQL to advise the cashier."""
from __future__ import annotations

from datetime import date
from uuid import UUID

from sqlalchemy import text

from edusync.adapters.postgres_fee_schedules import PostgresFeeScheduleRepository
from edusync.adapters.postgres_finance_checkout import PostgresFinanceCheckoutRepository
from edusync.modules.finance_checkout.application.guidance_queries import CheckoutGuidance
from edusync.modules.finance_checkout.domain.guidance import OpenFee


def checkout_guidance(conn, school_id: UUID) -> CheckoutGuidance:
    return CheckoutGuidance(PostgresGuidanceReader(conn, school_id), date.today())


class PostgresGuidanceReader:
    def __init__(self, conn, school_id: UUID):
        self.conn, self.school_id = conn, school_id

    def open_fees(self, enrollment_id):
        rows = self.conn.execute(text("""SELECT fc.*,upper(coalesce(ft.code,'')) fee_code FROM finance_charges fc LEFT JOIN fee_types ft ON ft.id=fc.fee_type_id
              WHERE fc.school_id=:sid AND fc.enrollment_id=:eid AND fc.status='ACTIVE' ORDER BY fc.due_date NULLS LAST,coalesce(fc.period_order,0),fc.label"""),
            {"sid": str(self.school_id), "eid": str(enrollment_id)}).mappings().all()
        payable = PostgresFinanceCheckoutRepository(self.conn)._cash_payable(self.school_id, rows)
        return [OpenFee(str(c.id), c.period_label or c.label, c.currency, c.remaining, r["fee_code"], r.get("due_date")) for r, c in zip(rows, payable) if c.remaining > 0]

    def registration(self, enrollment_id):
        return PostgresFeeScheduleRepository(self.conn).registration_bundle_due(self.school_id, enrollment_id)

    def billed_codes(self, enrollment_id, codes):
        return set(self.conn.execute(text("""SELECT DISTINCT upper(ft.code) FROM finance_charges fc JOIN fee_types ft ON ft.id=fc.fee_type_id
              WHERE fc.school_id=:sid AND fc.enrollment_id=:eid AND upper(ft.code)=ANY(:c)"""),
            {"sid": str(self.school_id), "eid": str(enrollment_id), "c": list(codes)}).scalars().all())
