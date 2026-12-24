"""Facts of the finance agent in PostgreSQL, and the answers of the families."""
from __future__ import annotations

from datetime import date

from sqlalchemy import text

from edusync.adapters import payment_rhythm_history as history
from edusync.adapters.charge_balance import still_owed
from edusync.adapters.class_scope import visible_class_ids
from edusync.adapters.postgres_finance_recovery import PostgresFinanceRecoveryRepository
from edusync.modules.finance_agent.domain.families import Answer, Plan
from edusync.modules.finance_agent.domain.letter import School

READ = "finance.recovery.monthly.read"
# The last day money came in for a pupil, whatever the fee and whatever the way (cash desk, takeover, outside the desk, salary).
_LAST = """
WITH pc AS (SELECT id,enrollment_id FROM finance_charges WHERE school_id=:s AND enrollment_id=ANY(CAST(:e AS uuid[])) AND status='ACTIVE')
SELECT enrollment_id,max(d) FROM (
  SELECT pc.enrollment_id,cs.business_date d FROM finance_payment_allocations a JOIN pc ON pc.id=a.charge_id
    JOIN finance_payments p ON p.id=a.payment_id AND p.school_id=a.school_id JOIN finance_cash_sessions cs ON cs.id=p.cash_session_id
   WHERE a.school_id=:s AND NOT EXISTS (SELECT 1 FROM finance_payment_reversals r WHERE r.payment_id=p.id)
  UNION ALL SELECT pc.enrollment_id,l.historical_paid_on FROM financial_history_import_ledger l JOIN pc ON pc.id=l.charge_id
   WHERE l.school_id=:s AND NOT EXISTS (SELECT 1 FROM financial_history_cancellations x WHERE x.ledger_id=l.id)
  UNION ALL SELECT pc.enrollment_id,CAST(g.created_at AS date) FROM finance_charge_regularizations g JOIN pc ON pc.id=g.charge_id
   WHERE g.school_id=:s AND g.reverses_id IS NULL AND NOT EXISTS (SELECT 1 FROM finance_charge_regularizations x WHERE x.reverses_id=g.id)
     AND NOT EXISTS (SELECT 1 FROM financial_history_import_ledger l WHERE l.regularization_id=g.id)
  UNION ALL SELECT pc.enrollment_id,CAST(n.confirmed_at AS date) FROM finance_noncash_settlements n JOIN pc ON pc.id=n.charge_id
   WHERE n.school_id=:s AND NOT EXISTS (SELECT 1 FROM finance_noncash_cancellations x WHERE x.settlement_id=n.id)
) paid WHERE d IS NOT NULL GROUP BY enrollment_id"""


class _School:
    def __init__(self, conn, actor):
        self.conn, self.actor = conn, actor

    def _run(self, sql, **params):
        return self.conn.execute(text(sql), {"s": str(self.actor.school_id), **params})


class PostgresAgentFacts(_School):
    def __init__(self, conn, actor):
        super().__init__(conn, actor)
        self.recovery = PostgresFinanceRecoveryRepository(conn)

    def year(self):
        return self.recovery.year(self.actor.school_id, None)

    def school(self):
        row = self._run("SELECT name,coalesce(city,''),coalesce(nullif(trim(phone),''),nullif(trim(contact_phone),''),'') FROM schools WHERE id=:s").one()
        return School(*row)

    def fees_due(self, year_id, today):
        rows = []
        for currency in ("CDF", "USD"):
            charges, _ = self.recovery.direction_report_rows(self.actor.school_id, year_id, currency, as_of=today, scopes=self.actor.scopes_for(READ))
            rows += [{**r, "currency": currency} for r in charges]
        return rows

    def answers(self, year_id):
        return {str(r[0]): Answer(r[1], r[2], r[3], r[4], r[5]) for r in self._run("""SELECT DISTINCT ON (c.family_id) c.family_id,c.outcome,
            CAST(c.answered_at AT TIME ZONE 'Africa/Lubumbashi' AS date),c.promised_on,c.note,u.full_name
            FROM finance_family_contacts c LEFT JOIN users u ON u.id=c.created_by WHERE c.school_id=:s AND c.academic_year_id=:y
            ORDER BY c.family_id,c.answered_at DESC,c.created_at DESC""", y=str(year_id))}

    def last_payments(self, enrollment_ids):
        return {str(r[0]): r[1] for r in self._run(_LAST, e=enrollment_ids)}

    def plans(self, enrollment_ids):
        return {str(r[0]): Plan(r[1], r[2], r[3], r[4]) for r in self._run("""SELECT enrollment_id,amount,currency,until_month,CAST(created_at AS date)
            FROM finance_payment_rhythms WHERE school_id=:s AND ended_at IS NULL AND enrollment_id=ANY(CAST(:e AS uuid[]))""", e=enrollment_ids)}

    def visits(self, enrollment_ids):
        return history.passages(self.conn, self.actor.school_id, enrollment_ids)

    def covered_fees(self):
        return {str(r[0]) for r in self._run(f"""SELECT charge_id FROM finance_charge_deferrals WHERE school_id=:s AND ended_at IS NULL AND until_date>=CURRENT_DATE
            UNION SELECT cr.charge_id FROM finance_charge_responsibilities cr JOIN finance_charges fc ON fc.id=cr.charge_id AND fc.school_id=cr.school_id
             WHERE cr.school_id=:s AND cr.status='PLANNED' AND cr.responsibility_type<>'FAMILY_CASH' AND cr.planned_amount>={still_owed('fc')}""")}

    def pupils_paid_by_salary(self):
        return {str(r[0]) for r in self._run("""SELECT l.student_id FROM staff_student_links l JOIN staff_student_finance_preferences p ON p.staff_student_link_id=l.id
            AND p.school_id=l.school_id WHERE l.school_id=:s AND l.active AND p.responsibility_mode<>'FAMILY' AND p.effective_from<=CURRENT_DATE
            AND (p.effective_until IS NULL OR p.effective_until>=CURRENT_DATE)""")}

    def my_open_desk(self) -> date | None:
        return self._run("SELECT min(business_date) FROM finance_cash_sessions WHERE school_id=:s AND membership_id=:m AND status='OPEN'",
                         m=str(self.actor.membership_id)).scalar()

    def desks_left_open(self, today):
        return [r[0] for r in self._run("""SELECT coalesce(nullif(trim(u.full_name),''),'Caissier') FROM finance_cash_sessions cs
            JOIN school_memberships m ON m.id=cs.membership_id LEFT JOIN users u ON u.id=m.user_id
            WHERE cs.school_id=:s AND cs.status='OPEN' AND cs.business_date<:d AND cs.membership_id<>:m ORDER BY cs.business_date""",
                                        d=today, m=str(self.actor.membership_id))]

    def receipts_waiting(self, cashier_id):
        row = self._run("""SELECT count(*) FILTER (WHERE j.status='PENDING'),count(*) FILTER (WHERE j.status='FAILED') FROM finance_receipt_print_jobs j
            JOIN finance_payments p ON p.id=j.payment_id AND p.school_id=j.school_id JOIN finance_cash_sessions cs ON cs.id=p.cash_session_id
            JOIN school_memberships m ON m.id=cs.membership_id WHERE j.school_id=:s AND (CAST(:u AS uuid) IS NULL OR m.user_id=CAST(:u AS uuid))""",
                        u=str(cashier_id) if cashier_id else None).first()
        return int(row[0]), int(row[1])

    def reversals_since(self, since):
        return int(self._run("SELECT count(*) FROM finance_payment_reversals WHERE school_id=:s AND performed_at>=:d", d=since).scalar())


class PostgresFamilyAnswers(_School):
    def follows(self, family_id, year_id):
        mine = visible_class_ids(self.conn.connection.driver_connection, self.actor.school_id, self.actor.scopes_for(READ))
        return self._run("""SELECT 1 FROM enrollments e JOIN students st ON st.id=e.student_id AND st.school_id=e.school_id WHERE e.school_id=:s
            AND st.family_id=:f AND e.academic_year_id=:y AND (CAST(:every AS boolean) OR e.class_id=ANY(CAST(:c AS uuid[]))) LIMIT 1""",
                         f=str(family_id), y=str(year_id), every=mine is None, c=[str(x) for x in mine or ()]).first() is not None

    def keep(self, family_id, year_id, answer, answered_at):
        return self._run("""INSERT INTO finance_family_contacts(school_id,academic_year_id,family_id,outcome,promised_on,note,answered_at,created_by)
            VALUES(:s,:y,:f,:o,:p,:n,:a,:u) RETURNING id""", y=str(year_id), f=str(family_id), o=answer.outcome, p=answer.promised_on, n=answer.note,
                         a=answered_at, u=str(self.actor.user_id)).scalar_one()
