"""Financial decisions in PostgreSQL: what the commands write, and the three registers (decisions, responsibilities, credits)."""
from __future__ import annotations

from sqlalchemy import text

from edusync.adapters.postgres_advance_funds import PostgresAdvanceFundsRepository
from edusync.adapters.postgres_financial_decisions import PostgresFinancialDecisionsRepository
from edusync.modules.finance_controls.domain.decisions import money

# N3-D: credits and overpayments are the Desktop « fonds anticipés » (received advances and decision credits).
_CREDIT_STATES = {"OPEN": "ACTIF", "CONSUMED": "EPUISE", "REFUNDED": "REMBOURSE", "CANCELLED": "ANNULE", "ALL": "ALL"}


class _Desk:
    def __init__(self, conn, actor):
        self.conn, self.actor, self.school_id = conn, actor, actor.school_id

    def _run(self, sql, **params):
        return self.conn.execute(text(sql), {"s": str(self.school_id), **params})

    def _one(self, sql, **params):
        row = self._run(sql, **params).mappings().first()
        return dict(row) if row else None

    def _rows(self, sql, **params):
        return [dict(r) for r in self._run(sql, **params).mappings().all()]


class PostgresDecisions(_Desk):
    def one_at_a_time(self, subject):
        self._run("SELECT pg_advisory_xact_lock(hashtextextended('finance-decision:'||:s||':'||:x,0))", x=str(subject))

    def year_start(self, enrollment_id):
        return self._run("SELECT y.start_date FROM enrollments e JOIN academic_years y ON y.id=e.academic_year_id WHERE e.id=:e AND e.school_id=:s", e=str(enrollment_id)).scalar()

    def owns_charge(self, enrollment_id, charge_id):
        return self._run("SELECT 1 FROM finance_charges WHERE id=:c AND enrollment_id=:e AND school_id=:s", c=charge_id, e=str(enrollment_id)).first() is not None

    def record(self, enrollment_id, rule):
        return self._one("""INSERT INTO finance_decisions(school_id,enrollment_id,charge_id,decision_type,currency,amount,reason,effective_date,created_by,
                scope_type,scope_ref,period_start,period_end,value_type,value_amount,priority,cumulative,effective_to,reference,model)
            VALUES(:s,:e,:ch,:k,:cur,:a,:r,COALESCE(:ef,CURRENT_DATE),:u,:st,:sr,:ps,:pe,:vt,:a,:p,:cu,:et,:ref,'DESKTOP') RETURNING *""",
                         e=str(enrollment_id), ch=rule.target if rule.scope_type == "CHARGE" else None, k=rule.kind, cur=rule.currency, a=rule.value, r=rule.reason,
                         ef=rule.effective_from, u=str(self.actor.user_id), st=rule.scope_type, sr=rule.target, ps=rule.period_start, pe=rule.period_end,
                         vt=rule.value_type, p=rule.priority, cu=rule.cumulative, et=rule.effective_to, ref=rule.reference)

    def enrollment_of(self, decision_id):
        return self._run("SELECT enrollment_id FROM finance_decisions WHERE id=:i AND school_id=:s AND status='ACTIVE'", i=str(decision_id)).scalar()

    def close_credits(self, decision_id, reason):
        return PostgresAdvanceFundsRepository(self.conn).close_decision_credits(self.school_id, decision_id, user_id=self.actor.user_id, reason=reason)

    def cancel(self, decision_id, reason):
        return self._one("""UPDATE finance_decisions SET status='CANCELLED',cancelled_by=:u,cancelled_at=now(),cancel_reason=:r
            WHERE id=:i AND school_id=:s AND status='ACTIVE' RETURNING *""", i=str(decision_id), u=str(self.actor.user_id), r=reason)

    def recalculate(self, school_id, enrollment_id):
        return PostgresFinancialDecisionsRepository(self.conn).recalculate(school_id, enrollment_id)


class PostgresGroupTargets(_Desk):
    def __init__(self, conn, actor, classes):
        super().__init__(conn, actor)
        self.classes = classes

    def current_year(self):
        return self._one("SELECT id,start_date FROM academic_years WHERE school_id=:s ORDER BY (status='ACTIVE') DESC,start_date DESC LIMIT 1")

    def fee_labels(self, codes):
        return {r["code"]: r["label"] for r in self._rows("SELECT upper(code) AS code,label FROM fee_types WHERE school_id=:s AND upper(code)=ANY(:c)", c=list(codes))}

    def staff_children(self, year_id):
        return self._rows("""SELECT DISTINCT e.id AS enrollment_id, concat_ws(' ', s.last_name, s.middle_name, s.first_name) AS student, sc.label AS class_label
            FROM staff_student_links l JOIN students s ON s.id=l.student_id AND s.school_id=l.school_id
            JOIN enrollments e ON e.student_id=s.id AND e.school_id=s.school_id AND e.academic_year_id=:y AND e.status='VALIDATED'
            JOIN school_classes sc ON sc.id=e.class_id
            WHERE l.school_id=:s AND l.active AND (CAST(:scope_all AS boolean) OR e.class_id=ANY(CAST(:scope_cids AS uuid[])))
            ORDER BY student""", y=str(year_id), **self.classes)

    def already_decided(self, enrollment_ids, codes):
        return {(str(r["enrollment_id"]), r["code"]) for r in self._rows("""SELECT DISTINCT enrollment_id,upper(scope_ref) code FROM finance_decisions WHERE school_id=:s
            AND enrollment_id=ANY(CAST(:e AS uuid[])) AND status='ACTIVE' AND scope_type='FEE_CODE' AND upper(scope_ref)=ANY(:c)""",
                                                                          e=[str(x) for x in enrollment_ids], c=list(codes))}


class PostgresResponsibilities(_Desk):
    def lock_charge(self, charge_id):
        return self._one("SELECT id,currency FROM finance_charges WHERE id=:c AND school_id=:s FOR UPDATE", c=str(charge_id))

    def remaining(self, charge_id):
        return money(PostgresFinancialDecisionsRepository(self.conn).explanation(self.school_id, charge_id)["remaining"])

    def replace_planned(self, charge, settler, amount, name, reference, reason):
        old = self._one("""UPDATE finance_charge_responsibilities SET status='CANCELLED',cancelled_at=now(),cancelled_by=:u,cancellation_reason='Remplacée'
            WHERE school_id=:s AND charge_id=:c AND status='PLANNED' RETURNING *""", u=str(self.actor.user_id), c=str(charge["id"]))
        new = self._one("""INSERT INTO finance_charge_responsibilities(school_id,charge_id,responsibility_type,responsible_name,planned_amount,currency,reference,reason,created_by)
            VALUES(:s,:c,:t,:n,:a,:cur,:ref,:r,:u) RETURNING *""", c=str(charge["id"]), t=settler, n=name, a=amount, cur=charge["currency"], ref=reference, r=reason,
                        u=str(self.actor.user_id))
        return new, old

    def set_payer(self, enrollment_id, payer, label, start, until, notes):
        return self._one("""INSERT INTO finance_responsibilities(school_id,enrollment_id,responsibility_mode,responsible_label,effective_from,effective_until,notes,created_by)
            SELECT e.school_id,e.id,:m,:l,:f,:t,:n,:u FROM enrollments e WHERE e.school_id=:s AND e.id=:e RETURNING *""", e=str(enrollment_id), m=payer, l=label, f=start,
                         t=until, n=notes, u=str(self.actor.user_id))


class PostgresDecisionRegisters(_Desk):
    """Read models of the screen « Décisions financières », limited to the classes given by the scope."""

    def decisions(self, status, **classes):
        return self._rows("""SELECT d.*,concat_ws(' ',s.last_name,s.middle_name,s.first_name) student,sc.label class_label,COALESCE(ft.label,CASE WHEN d.scope_type='FEE_CODE' THEN (SELECT f2.label FROM fee_types f2 WHERE f2.school_id=d.school_id AND upper(f2.code)=upper(d.scope_ref) LIMIT 1)
            WHEN d.scope_type='FEE_CATEGORY' THEN (SELECT fcat.label FROM fee_categories fcat WHERE fcat.school_id=d.school_id AND upper(fcat.code)=upper(d.scope_ref) LIMIT 1) END) fee_label
            FROM finance_decisions d JOIN enrollments e ON e.id=d.enrollment_id JOIN students s ON s.id=e.student_id JOIN school_classes sc ON sc.id=e.class_id
            LEFT JOIN finance_charges ch ON ch.id=d.charge_id LEFT JOIN fee_types ft ON ft.id=ch.fee_type_id
            WHERE d.school_id=:s AND (:st='ALL' OR d.status=:st) AND (CAST(:scope_all AS boolean) OR e.class_id=ANY(CAST(:scope_cids AS uuid[]))) ORDER BY d.effective_date DESC,d.created_at DESC""", st=status, **classes)

    def responsibilities(self, **classes):
        return self._rows("""SELECT DISTINCT ON(r.enrollment_id) r.*,concat_ws(' ',s.last_name,s.middle_name,s.first_name) student,sc.label class_label
            FROM finance_responsibilities r JOIN enrollments e ON e.id=r.enrollment_id JOIN students s ON s.id=e.student_id JOIN school_classes sc ON sc.id=e.class_id
            WHERE r.school_id=:s AND (CAST(:scope_all AS boolean) OR e.class_id=ANY(CAST(:scope_cids AS uuid[]))) ORDER BY r.enrollment_id,r.effective_from DESC,r.created_at DESC""", **classes)

    def credits(self, status, **classes):
        return self._rows("""SELECT f.id,f.enrollment_id,f.currency,f.amount original_amount,f.allocated_amount consumed_amount,f.available_amount remaining,
     f.origin_type origin,f.status,f.receipt_number,f.received_at created_at,concat_ws(' ',s.last_name,s.middle_name,s.first_name) student,sc.label class_label
     FROM finance_advance_fund_state f JOIN enrollments e ON e.id=f.enrollment_id JOIN students s ON s.id=e.student_id JOIN school_classes sc ON sc.id=e.class_id
     WHERE f.school_id=:s AND (:st='ALL' OR f.status=:st) AND (CAST(:scope_all AS boolean) OR e.class_id=ANY(CAST(:scope_cids AS uuid[]))) ORDER BY f.received_at DESC""", st=_CREDIT_STATES[status], **classes)
