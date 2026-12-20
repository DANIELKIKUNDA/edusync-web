"""The pupils' accounts read in PostgreSQL for the cash desk. The whole school costs the same number of reads as one pupil."""
from __future__ import annotations

from uuid import UUID

from sqlalchemy import text

from edusync.adapters.charge_balance import still_owed
from edusync.adapters.postgres_fee_schedules import PostgresFeeScheduleRepository
from edusync.adapters.postgres_payment_ledger import registration_due
from edusync.modules.finance_checkout.application.account_queries import PupilAccounts


def pupil_accounts(checkout, school_id: UUID) -> PupilAccounts:
    return PupilAccounts(PostgresAccountReader(checkout, school_id))


class PostgresAccountReader:
    def __init__(self, checkout, school_id: UUID):
        self.checkout, self.conn, self.school_id = checkout, checkout.conn, school_id

    def _rows(self, sql, **params):
        return [dict(r) for r in self.conn.execute(text(sql), {"sid": str(self.school_id), **params}).mappings().all()]

    def search(self, words, limit=12):
        return self._rows(f"""SELECT s.id student_id,s.family_id,s.matricule,s.last_name,s.middle_name,s.first_name,f.display_name family_name,f.phone,
              e.id enrollment_id,c.label class_label,y.label academic_year,y.status academic_year_status,
              EXISTS(SELECT 1 FROM enrollments oe JOIN academic_years oy ON oy.id=oe.academic_year_id
                     JOIN finance_charges fc ON fc.enrollment_id=oe.id AND fc.school_id=oe.school_id AND fc.status='ACTIVE' AND {still_owed('fc')}>0
                     WHERE oe.school_id=s.school_id AND oe.student_id=s.id AND oy.status IN ('CLOSED','ARCHIVED')) has_old_debt
              FROM students s JOIN families f ON f.id=s.family_id
              JOIN LATERAL (SELECT ee.* FROM enrollments ee JOIN academic_years yy ON yy.id=ee.academic_year_id WHERE ee.school_id=s.school_id AND ee.student_id=s.id
                            ORDER BY (yy.status='ACTIVE') DESC,yy.start_date DESC LIMIT 1) e ON true
              JOIN academic_years y ON y.id=e.academic_year_id JOIN school_classes c ON c.id=e.class_id
              WHERE s.school_id=:sid AND (s.matricule ILIKE :q OR concat_ws(' ',s.last_name,s.middle_name,s.first_name) ILIKE :q OR f.display_name ILIKE :q OR coalesce(f.phone,'') ILIKE :q)
              ORDER BY (y.status='ACTIVE') DESC,s.last_name,s.middle_name,s.first_name LIMIT :lim""", q=f"%{words.strip()}%", lim=limit)

    def children_of(self, family_id):
        return self._rows("""SELECT s.id student_id,s.family_id,s.matricule,s.last_name,s.middle_name,s.first_name,e.id enrollment_id,c.label class_label
              FROM students s JOIN enrollments e ON e.student_id=s.id AND e.school_id=s.school_id AND e.status='VALIDATED'
              JOIN academic_years y ON y.id=e.academic_year_id AND y.status='ACTIVE' JOIN school_classes c ON c.id=e.class_id
              WHERE s.school_id=:sid AND s.family_id=:fid AND s.status='ACTIVE' ORDER BY s.last_name,s.middle_name,s.first_name""", fid=str(family_id))

    def pupils_of_the_year(self, limit):
        return self._rows("""SELECT s.id student_id,s.family_id,s.matricule,s.last_name,s.middle_name,s.first_name,f.display_name family_name,f.phone,
              e.id enrollment_id,c.label class_label,y.label academic_year,y.status academic_year_status
              FROM enrollments e JOIN academic_years y ON y.id=e.academic_year_id AND y.status='ACTIVE' JOIN students s ON s.id=e.student_id AND s.school_id=e.school_id
              JOIN families f ON f.id=s.family_id JOIN school_classes c ON c.id=e.class_id
              WHERE e.school_id=:sid AND e.status='VALIDATED' ORDER BY s.last_name,s.middle_name,s.first_name LIMIT :lim""", lim=limit)

    def charges(self, enrollment_ids):
        rows = self._rows("""SELECT enrollment_id,id,label,currency,net_amount,paid_amount,periodicity,period_label,period_order,sequence_group,sequence_order
              FROM finance_charges WHERE school_id=:sid AND enrollment_id=ANY(CAST(:ids AS uuid[])) AND status='ACTIVE'
              ORDER BY currency,coalesce(period_order,0),due_date NULLS LAST,label""", ids=[str(e) for e in enrollment_ids])
        found: dict = {}
        for row, charge in zip(rows, self.checkout._cash_payable(self.school_id, rows)):
            found.setdefault(UUID(str(row.pop("enrollment_id"))), []).append((row, charge))
        return found

    def required_at_enrollment(self, enrollment_ids):
        due = PostgresFeeScheduleRepository(self.conn).registration_bundles_due(self.school_id, enrollment_ids)
        return {UUID(e): registration_due(d).month_exceptions for e, d in due.items()}

    def payment_plans(self):
        return {str(r["enrollment_id"]): {"id": str(r["id"]), "amount": str(r["amount"]), "currency": r["currency"], "until_month": r["until_month"], "reason": r["reason"]}
                for r in self._rows("""SELECT id,enrollment_id,amount,currency,to_char(until_month,'YYYY-MM') until_month,reason
                      FROM finance_payment_rhythms WHERE school_id=:sid AND ended_at IS NULL""")}

    def old_debts(self, student_id):
        return self._rows(f"""SELECT e.id enrollment_id,y.id academic_year_id,y.label academic_year,c.label class_label,
              fc.id charge_id,fc.label,fc.currency,fc.net_amount,fc.paid_amount,{still_owed('fc')} remaining,fc.period_label,fc.periodicity
              FROM enrollments e JOIN academic_years y ON y.id=e.academic_year_id JOIN school_classes c ON c.id=e.class_id
              JOIN finance_charges fc ON fc.enrollment_id=e.id AND fc.school_id=e.school_id AND fc.status='ACTIVE' AND {still_owed('fc')}>0
              WHERE e.school_id=:sid AND e.student_id=:student AND y.status IN ('CLOSED','ARCHIVED')
              ORDER BY y.start_date DESC,fc.due_date NULLS LAST,fc.label""", student=str(student_id))
