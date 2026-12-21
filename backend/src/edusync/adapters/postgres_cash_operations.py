"""Expenses, corrections of payments and the school's cash day in PostgreSQL."""
from __future__ import annotations

from decimal import Decimal
from uuid import uuid4

from sqlalchemy import text

from edusync.adapters.postgres_cash_integrity import PostgresCashIntegrityRepository
from edusync.modules.finance_cash.domain.correction import Due


class _Desk:
    def __init__(self, conn, actor):
        self.conn, self.school_id, self.user_id, self.membership_id = conn, actor.school_id, actor.user_id, actor.membership_id
        self.integrity = PostgresCashIntegrityRepository(conn)

    def _run(self, sql, **params):
        return self.conn.execute(text(sql), {"s": self.school_id, **params})

    def _rows(self, sql, **params):
        return [dict(r) for r in self._run(sql, **params).mappings().all()]

    def _one(self, sql, **params):
        row = self._run(sql, **params).mappings().first()
        return dict(row) if row else None

    def today(self):
        return self.integrity.today()

    def require_school_day_open(self, day):
        self.integrity.require_day_open(self.school_id, day)


class PostgresExpenseLedger(_Desk):
    def sources(self):
        """The fees an expense may be taken from (owner, 2026-11-22)."""
        rows = self._rows("SELECT id,code,label FROM fee_types WHERE school_id=:s AND enabled ORDER BY regulatory DESC,label")
        return [{"id": str(r["id"]), "code": r["code"], "label": r["label"]} for r in rows]

    def fee_label(self, fee_type_id):
        return self._run("SELECT label FROM fee_types WHERE id=:f AND school_id=:s", f=fee_type_id).scalar()

    def open_session(self):
        return self._one("""SELECT id, business_date FROM finance_cash_sessions WHERE school_id=:s AND membership_id=:m AND status='OPEN'
            ORDER BY opened_at DESC LIMIT 1 FOR UPDATE""", m=self.membership_id)

    def require_session_of_today(self, day):
        self.integrity.require_session_of_today(day)

    def save_expense(self, session_id, expense):
        expense_id = uuid4()
        self._run("""INSERT INTO finance_cash_expenses(id,school_id,cash_session_id,actor_user_id,label,amount,currency,category,reason,reference,fee_type_id)
            VALUES(:id,:s,:cs,:u,:l,:a,:cur,:cat,:r,:ref,:fee)""", id=expense_id, cs=session_id, u=self.user_id, l=expense.category[:180], a=expense.amount,
                  cur=expense.currency, cat=expense.category[:80], r=expense.reason, ref=(expense.reference or "")[:80] or None, fee=expense.fee_type_id)
        self._run("""INSERT INTO finance_cash_events(school_id,cash_session_id,actor_user_id,event_type,payload)
            VALUES(:s,:cs,:u,'EXPENSE',jsonb_build_object('expense_id',CAST(:e AS text),'amount',CAST(:a AS text),'currency',CAST(:cur AS text)))""",
                  cs=session_id, u=self.user_id, e=str(expense_id), a=str(expense.amount), cur=expense.currency)
        return expense_id


class PostgresCorrectionLedger(_Desk):
    def payment(self, payment_id):
        return self._one("""SELECT p.*, s.membership_id AS session_membership, s.status AS session_status, s.business_date
            FROM finance_payments p JOIN finance_cash_sessions s ON s.id=p.cash_session_id WHERE p.id=:id AND p.school_id=:s""", id=payment_id)

    def already_corrected(self, payment_id):            # append-only: the unique counter-entry prevents a double
        return self._run("SELECT 1 FROM finance_payment_reversals WHERE payment_id=:id", id=payment_id).first() is not None

    def save_reversal(self, payment, kind, reason, authority, *, session_id, day):
        reversal_id = uuid4()
        self._run("""INSERT INTO finance_payment_reversals(id,school_id,payment_id,reversal_type,amount,currency,reason,authority,cash_session_id,business_date,performed_by)
            VALUES(:id,:s,:p,:t,:a,:cur,:r,:auth,:cs,:d,:u)""", id=reversal_id, p=payment["id"], t=kind, a=payment["amount"], cur=payment["currency"], r=reason,
                  auth=authority, cs=session_id, d=day, u=self.user_id)
        return reversal_id

    def release_charges(self, payment_id):
        allocations = self._rows("SELECT charge_id, amount FROM finance_payment_allocations WHERE payment_id=:p", p=payment_id)
        for a in allocations:
            self._settle(a["charge_id"], -a["amount"])
        return len(allocations)

    def _settle(self, charge_id, amount):
        self._run("UPDATE finance_charges SET paid_amount=paid_amount+:a, updated_at=now() WHERE id=:c AND school_id=:s", a=amount, c=charge_id)

    def note_reversal(self, session_id, payment_id, kind):
        self._run("""INSERT INTO finance_cash_events(school_id,cash_session_id,actor_user_id,event_type,payload)
            VALUES(:s,:cs,:u,'REVERSAL',jsonb_build_object('payment_id',CAST(:p AS text),'type',CAST(:t AS text)))""", cs=session_id, u=self.user_id, p=str(payment_id), t=kind)

    def pays_in_advance(self, payment_id):
        return self._run("SELECT 1 FROM finance_advance_allocations WHERE payment_id=:p", p=payment_id).first() is not None

    def pupil_exists(self, enrollment_id):
        return self._run("SELECT 1 FROM enrollments WHERE id=:e AND school_id=:s", e=enrollment_id).first() is not None

    def dues(self, enrollment_id, charge_ids):
        rows = self._rows("""SELECT id, currency, effective_net_amount - (paid_amount + outside_cash_amount) AS remaining FROM finance_charge_effective
            WHERE school_id=:s AND enrollment_id=:e AND id = ANY(:ids) ORDER BY coalesce(period_order,999), coalesce(sequence_order,999)""",
                          e=enrollment_id, ids=[str(c) for c in charge_ids])
        return [Due(r["id"], r["currency"], Decimal(r["remaining"])) for r in rows]

    def copy_payment(self, payment, enrollment_id, plan):
        from edusync.adapters.postgres_finance_checkout import PostgresFinanceCheckoutRepository
        new_id, receipt = uuid4(), PostgresFinanceCheckoutRepository(self.conn).next_receipt_number(self.school_id)
        self._run("""INSERT INTO finance_payments(id,school_id,enrollment_id,cash_session_id,actor_user_id,amount,currency,receipt_number,idempotency_key,
              payment_mode,payment_reference,created_at) VALUES(:id,:s,:e,:cs,:actor,:a,:cur,:r,:k,:mode,:ref,:at)""", id=new_id, e=enrollment_id,
                  cs=payment["cash_session_id"], actor=payment["actor_user_id"], a=payment["amount"], cur=payment["currency"], r=receipt, k=f"reassign:{payment['id']}",
                  mode=payment.get("payment_mode") or "CASH", ref=payment.get("payment_reference"), at=payment["created_at"])
        for charge_id, amount in plan:
            self._run("INSERT INTO finance_payment_allocations(id,school_id,payment_id,charge_id,amount) VALUES(:id,:s,:p,:c,:a)", id=uuid4(), p=new_id, c=charge_id, a=amount)
            self._settle(charge_id, amount)
        return new_id, receipt

    def save_reassignment(self, payment, new_payment_id, enrollment_id, reason, authority):
        self._run("""INSERT INTO finance_payment_reassignments(school_id,old_payment_id,new_payment_id,from_enrollment_id,to_enrollment_id,reason,authority,performed_by)
            VALUES(:s,:o,:n,:f,:t,:r,:auth,:u)""", o=payment["id"], n=new_payment_id, f=payment["enrollment_id"], t=enrollment_id, r=reason, auth=authority, u=self.user_id)


class PostgresSchoolDay(_Desk):
    """Reads the school's day (SchoolDayReader) and closes or reopens it (SchoolDayLedger)."""

    def day_of(self, moment):
        return self._run("SELECT CAST(CAST(:t AS timestamptz) AS date)", t=moment).scalar_one()

    def day(self, day):
        return self.integrity.day_row(self.school_id, day)

    def operations(self, day):
        return self.integrity.day_operations(self.school_id, day)

    def by_fee(self, day):
        return self.integrity.day_by_fee(self.school_id, day)

    def session_counts(self, day):
        row = self._one("SELECT count(*) FILTER (WHERE status='OPEN') AS open, count(*) AS total FROM finance_cash_sessions WHERE school_id=:s AND business_date=:d", d=day)
        return int(row["open"]), int(row["total"])

    def snapshots(self, day):
        return self._rows("""SELECT sn.currency, sn.entries, sn.outflows, sn.net, sn.sessions, sn.closed_at, u.full_name AS closed_by_name
            FROM finance_cash_day_snapshots sn JOIN finance_cash_days d ON d.id=sn.cash_day_id LEFT JOIN users u ON u.id=sn.closed_by
            WHERE d.school_id=:s AND d.business_date=:d ORDER BY sn.closed_at, sn.currency""", d=day)

    def lock(self, day):
        self._run("INSERT INTO finance_cash_days(school_id,business_date) VALUES(:s,:d) ON CONFLICT (school_id,business_date) DO NOTHING", d=day)
        return self._one("SELECT * FROM finance_cash_days WHERE school_id=:s AND business_date=:d FOR UPDATE", d=day)

    def close(self, day_id, totals, sessions):
        for t in totals:
            self._run("""INSERT INTO finance_cash_day_snapshots(school_id,cash_day_id,currency,entries,outflows,net,sessions,closed_by,closed_at)
                VALUES(:s,:d,:cur,:e,:o,:n,:k,:u,now())""", d=day_id, cur=t["currency"], e=t["entries"], o=t["outflows"], n=t["net"], k=sessions, u=self.user_id)
        self._run("UPDATE finance_cash_days SET status='CLOSED',closed_at=now(),closed_by=:u WHERE id=:id AND school_id=:s", u=self.user_id, id=day_id)

    def reopen(self, day_id, reason):
        self._run("UPDATE finance_cash_days SET status='OPEN',reopened_at=now(),reopened_by=:u,reopen_reason=:r WHERE id=:id AND school_id=:s", u=self.user_id, r=reason, id=day_id)


def school_name(conn, school_id):
    return conn.execute(text("SELECT name FROM schools WHERE id=:s"), {"s": str(school_id)}).scalar_one_or_none() or "École"


class SupervisionCashNotice:
    """Automatic alerts to the finance supervision (owner request 2026-11-08)."""

    def __init__(self, conn, services, actor):
        self.conn, self.services, self.actor = conn, services, actor

    def payment_reversed(self, reversal, reason):
        from edusync.modules.alerts.application.school_alerts import payment_reversed
        name = self.conn.execute(text("SELECT coalesce(nullif(trim(full_name),''),email) FROM users WHERE id=:u"), {"u": str(self.actor.user_id)}).scalar() or "un membre"
        payment_reversed(self.conn, services=self.services, school_id=self.actor.school_id, receipt=reversal["receipt_number"], amount=reversal["amount"],
                         currency=reversal["currency"] or "CDF", kind=reversal["reversal_type"], reason=reason, actor_name=name, actor_user_id=self.actor.user_id,
                         reversal_id=reversal["id"])

    def day_closed(self, report):
        from edusync.modules.alerts.application.school_alerts import cash_day_closed
        cash_day_closed(self.conn, services=self.services, school_id=self.actor.school_id, report=report, actor_user_id=self.actor.user_id)
