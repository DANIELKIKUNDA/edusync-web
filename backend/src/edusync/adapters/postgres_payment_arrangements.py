"""Reports, payment plans and takeover lines in PostgreSQL."""
from __future__ import annotations

import json

from sqlalchemy import text

from edusync.adapters import payment_rhythm_history as history
from edusync.adapters.class_scope import visible_class_ids
from edusync.adapters.postgres_fee_schedules import PostgresFeeScheduleRepository
from edusync.modules.finance_controls.domain.arrangements import CurrentEnrollment, OutOfScope

_CURRENT = """SELECT e.id,e.student_id,y.start_date year_start,y.end_date year_end FROM enrollments e
  JOIN academic_years y ON y.id=e.academic_year_id AND y.status='ACTIVE' WHERE e.school_id=:s AND e.status='VALIDATED' AND """


class _School:
    def __init__(self, conn, actor):
        self.conn, self.actor, self.school_id = conn, actor, actor.school_id

    def _run(self, sql, **params):
        return self.conn.execute(text(sql), {"s": str(self.school_id), **params})

    def _one(self, sql, **params):
        row = self._run(sql, **params).mappings().first()
        return dict(row) if row else None

    def _rows(self, sql, **params):
        return [dict(r) for r in self._run(sql, **params).mappings().all()]

    def current_enrollment(self, student_id):
        row = self._one(_CURRENT + "e.student_id=:x", x=str(student_id))
        return CurrentEnrollment(**row) if row else None


class PostgresPupilScope(_School):
    def __init__(self, conn, actor, capability):
        super().__init__(conn, actor)
        self.capability = capability

    def classes(self):
        visible = visible_class_ids(self.conn.connection.driver_connection, self.school_id, self.actor.scopes_for(self.capability))
        return {"scope_all": visible is None, "scope_cids": [str(x) for x in (visible or ())]}

    def require_pupil(self, student_id):
        self._require("SELECT 1 FROM enrollments e WHERE e.school_id=:s AND e.student_id=:x", student_id)

    def require_enrollment(self, enrollment_id):
        self._require("SELECT 1 FROM enrollments e WHERE e.school_id=:s AND e.id=:x", enrollment_id)

    def require_charge(self, charge_id):
        self._require("SELECT 1 FROM finance_charges fc JOIN enrollments e ON e.id=fc.enrollment_id WHERE fc.school_id=:s AND fc.id=:x", charge_id)

    def _require(self, sql, wanted):
        classes = self.classes()
        if not classes["scope_all"] and self._run(sql + " AND e.class_id=ANY(CAST(:cids AS uuid[]))", x=str(wanted), cids=classes["scope_cids"]).first() is None:
            raise OutOfScope("Cet élève est hors de votre périmètre")


class PostgresDeferrals(_School):
    def student_of(self, enrollment_id):
        return self._run("SELECT student_id FROM enrollments WHERE school_id=:s AND id=:e", e=str(enrollment_id)).scalar()

    def enrollment(self, enrollment_id):
        row = self._one(_CURRENT + "e.id=:x", x=str(enrollment_id))
        return CurrentEnrollment(**row) if row else None

    def registration_due(self, enrollment_id):
        return PostgresFeeScheduleRepository(self.conn).registration_bundle_due(self.school_id, enrollment_id)

    def of_enrollment(self, enrollment_id):
        return self._rows("""SELECT d.id,d.charge_id,fc.label,fc.currency,d.until_date,d.reason,d.created_at,d.ended_at,d.end_reason,
            (d.ended_at IS NULL AND d.until_date>=CURRENT_DATE) active,(d.ended_at IS NULL AND d.until_date<CURRENT_DATE) expired,
            greatest(0,fc.net_amount-fc.paid_amount) balance,u.full_name created_by_name
            FROM finance_charge_deferrals d JOIN finance_charges fc ON fc.id=d.charge_id AND fc.school_id=d.school_id LEFT JOIN users u ON u.id=d.created_by
            WHERE d.school_id=:s AND fc.enrollment_id=:e ORDER BY d.created_at DESC""", e=str(enrollment_id))

    def is_deferred(self, charge_id):
        return self._run("SELECT 1 FROM finance_charge_deferrals WHERE school_id=:s AND charge_id=:c AND ended_at IS NULL AND until_date>=CURRENT_DATE",
                         c=str(charge_id)).first() is not None

    def close_expired(self, charge_id):
        self._run("""UPDATE finance_charge_deferrals SET ended_at=now(),ended_by=:u,end_reason='Date limite dépassée' WHERE school_id=:s AND charge_id=:c
            AND ended_at IS NULL AND until_date<CURRENT_DATE""", c=str(charge_id), u=str(self.actor.user_id))

    def open(self, charge_id, until, reason):
        return self._run("""INSERT INTO finance_charge_deferrals(school_id,charge_id,until_date,reason,created_by) VALUES(:s,:c,:d,:r,:u)
            ON CONFLICT (school_id,charge_id) WHERE ended_at IS NULL DO NOTHING RETURNING id""", c=str(charge_id), d=until, r=reason, u=str(self.actor.user_id)).scalar()

    def open_charge(self, deferral_id):
        return self._run("SELECT charge_id FROM finance_charge_deferrals WHERE school_id=:s AND id=:i AND ended_at IS NULL", i=str(deferral_id)).scalar()

    def end(self, deferral_id, reason):
        return self._run("UPDATE finance_charge_deferrals SET ended_at=now(),ended_by=:u,end_reason=:r WHERE school_id=:s AND id=:i AND ended_at IS NULL",
                         i=str(deferral_id), u=str(self.actor.user_id), r=reason).rowcount > 0


def open_rhythm(conn, school_id, enrollment_id):
    """The plan in force, for the pupil record and the cash desk."""
    row = conn.execute(text("""SELECT r.id,r.amount,r.currency,to_char(r.until_month,'YYYY-MM') until_month,to_char(r.start_month,'YYYY-MM') start_month,r.reason,
        r.created_at,u.full_name created_by_name FROM finance_payment_rhythms r LEFT JOIN users u ON u.id=r.created_by
        WHERE r.school_id=:s AND r.enrollment_id=:e AND r.ended_at IS NULL"""), {"s": str(school_id), "e": str(enrollment_id)}).mappings().first()
    return json.loads(json.dumps(dict(row), default=str)) if row else None


class PostgresPaymentPlans(_School):
    def __init__(self, conn, actor, scope):
        super().__init__(conn, actor)
        self.scope = scope

    def current(self, enrollment_id):
        return open_rhythm(self.conn, self.school_id, enrollment_id)

    def charges(self, enrollment_id):
        from edusync.adapters.postgres_finance_checkout import PostgresFinanceCheckoutRepository
        return PostgresFinanceCheckoutRepository(self.conn).charges(self.school_id, enrollment_id)

    def passages(self, enrollment_ids):
        return history.passages(self.conn, self.school_id, enrollment_ids)

    def monthly_dues(self, enrollment_ids):
        return history.monthly_dues(self.conn, self.school_id, enrollment_ids)

    def pupils_without_plan(self):
        return self._rows("""SELECT e.id enrollment_id,s.id student_id,concat_ws(' ',s.last_name,s.middle_name,s.first_name) student,sc.label class_label
            FROM enrollments e JOIN academic_years y ON y.id=e.academic_year_id AND y.status='ACTIVE'
            JOIN students s ON s.id=e.student_id AND s.school_id=e.school_id JOIN school_classes sc ON sc.id=e.class_id
            WHERE e.school_id=:s AND e.status='VALIDATED' AND (CAST(:scope_all AS boolean) OR e.class_id=ANY(CAST(:scope_cids AS uuid[])))
              AND NOT EXISTS (SELECT 1 FROM finance_payment_rhythms r WHERE r.school_id=e.school_id AND r.enrollment_id=e.id AND r.ended_at IS NULL)
            ORDER BY sc.label,s.last_name,s.first_name""", **self.scope.classes())

    def open(self, enrollment_id, plan, reason):
        return self._run("""INSERT INTO finance_payment_rhythms(school_id,enrollment_id,amount,currency,until_month,start_month,reason,created_by)
            VALUES(:s,:e,:a,:cur,:m,:st,:r,:u) ON CONFLICT (school_id,enrollment_id) WHERE ended_at IS NULL DO NOTHING RETURNING id""",
                         e=str(enrollment_id), a=plan.amount, cur=plan.currency, m=plan.until, st=plan.start, r=reason, u=str(self.actor.user_id)).scalar()

    def pupil_of(self, plan_id):
        return self._one("""SELECT r.enrollment_id,e.student_id FROM finance_payment_rhythms r JOIN enrollments e ON e.id=r.enrollment_id AND e.school_id=r.school_id
            WHERE r.school_id=:s AND r.id=:i AND r.ended_at IS NULL""", i=str(plan_id))

    def end(self, plan_id, reason):
        return self._run("UPDATE finance_payment_rhythms SET ended_at=now(),ended_by=:u,end_reason=:r WHERE school_id=:s AND id=:i AND ended_at IS NULL",
                         i=str(plan_id), u=str(self.actor.user_id), r=reason).rowcount > 0


class PostgresHistoryLines(_School):
    def line(self, line_id):
        return self._one("""SELECT l.id,l.charge_id,l.regularization_id,l.amount,l.currency,l.historical_paid_on,l.historical_reference,fc.label
            FROM financial_history_import_ledger l JOIN finance_charges fc ON fc.id=l.charge_id AND fc.school_id=l.school_id
            WHERE l.school_id=:s AND l.id=:i""", i=str(line_id))

    def is_cancelled(self, line_id):
        return self._run("SELECT 1 FROM financial_history_cancellations WHERE school_id=:s AND ledger_id=:i", i=str(line_id)).first() is not None

    def settlement(self, regularization_id):
        return self._one("SELECT amount,reference,created_at FROM finance_charge_regularizations WHERE school_id=:s AND id=:g", g=str(regularization_id))

    def cancel(self, line, settlement, reason):
        # same date as the cancelled line: the money was never received, the totals of that period are corrected, not today's
        counter_entry = self._run("""INSERT INTO finance_charge_regularizations(school_id,charge_id,amount,reason,reference,actor_user_id,created_at,reverses_id)
            VALUES(:s,:c,:a,:r,:ref,:u,:dt,:g) RETURNING id""", c=str(line["charge_id"]), a=-settlement["amount"], r=("Annulation de reprise : " + reason)[:240],
                                  ref=settlement["reference"], u=str(self.actor.user_id), dt=settlement["created_at"], g=str(line["regularization_id"])).scalar_one()
        return self._run("""INSERT INTO financial_history_cancellations(school_id,ledger_id,reversal_regularization_id,reason,cancelled_by)
            VALUES(:s,:l,:g,:r,:u) RETURNING id""", l=str(line["id"]), g=str(counter_entry), r=reason, u=str(self.actor.user_id)).scalar_one()
