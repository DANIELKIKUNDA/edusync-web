"""SQL of school_alerts.py, moved out of the route (architecture of 20/12/2026)."""
from __future__ import annotations

from sqlalchemy import text
from edusync.adapters.charge_balance import still_owed



class PostgresSchoolAlertsDesk:
    def __init__(self, connection):
        self.connection = connection

    def select_rbac_assignments(self, params):
        return self.connection.execute(text("""
        SELECT DISTINCT a.user_id
          FROM rbac_assignments a
          JOIN rbac_role_capabilities rc ON rc.role_id=a.role_id AND rc.capability_code = ANY(CAST(:caps AS text[]))
          JOIN school_memberships m ON m.id=a.membership_id AND m.school_id=a.school_id AND m.active
         WHERE a.school_id=:s AND a.active AND a.valid_from<=now() AND (a.valid_until IS NULL OR a.valid_until>now())
           AND (CAST(:sec AS text) IS NULL
                OR NOT EXISTS (SELECT 1 FROM rbac_assignment_scopes x WHERE x.assignment_id=a.id AND x.scope_type='SECTION')
                OR EXISTS (SELECT 1 FROM rbac_assignment_scopes x WHERE x.assignment_id=a.id AND x.scope_type='SECTION' AND upper(x.scope_value)=upper(:sec)))
    """), params).mappings().all()

    def select_rbac_assignments_2(self, params):
        return self.connection.execute(text("""
        SELECT DISTINCT a.user_id
          FROM rbac_assignments a
          JOIN rbac_role_capabilities rc ON rc.role_id=a.role_id AND rc.capability_code=:cap
          JOIN school_memberships m ON m.id=a.membership_id AND m.school_id=a.school_id AND m.active
         WHERE a.school_id=:s AND a.active AND a.valid_from<=now() AND (a.valid_until IS NULL OR a.valid_until>now())
           AND (CAST(:st AS text) IS NULL OR CAST(:sv AS text) IS NULL
                OR NOT EXISTS (SELECT 1 FROM rbac_assignment_scopes x WHERE x.assignment_id=a.id AND x.scope_type=:st)
                OR EXISTS (SELECT 1 FROM rbac_assignment_scopes x WHERE x.assignment_id=a.id AND x.scope_type=:st
                           AND upper(x.scope_value)=upper(:sv)))
    """), params).mappings().all()

    def select_users(self, params):
        return self.connection.execute(text("""SELECT id, email, nullif(trim(full_name),'') FROM users
                WHERE id = ANY(CAST(:ids AS uuid[])) AND active"""), params).all()

    def select_notifications(self, params):
        return self.connection.execute(text("""SELECT 1 FROM notifications WHERE school_id=:s AND user_id=:u AND category=:c AND title=:t AND body=:b
                    AND created_at > now() - interval '1 day' LIMIT 1"""), params).first()

    def insert_notifications(self, params):
        return self.connection.execute(text("""INSERT INTO notifications(school_id,user_id,category,severity,title,body,link_path)
                    VALUES(:s,:u,:c,:sev,:t,:b,:l)"""), params)

    def select_notifications_2(self, params):
        return self.connection.execute(text("""SELECT 1 FROM notifications WHERE school_id=:s AND user_id=:u AND category=:c
                    AND title=:t AND created_at>now()-interval '20 hours' LIMIT 1"""), params).first()

    def count_finance_payments(self, params):
        return self.connection.execute(text("SELECT count(*) FROM finance_payments WHERE school_id=:s AND cash_session_id=:cs"), params).scalar_one()

    def select_finance_payments(self, params):
        return self.connection.execute(text("""SELECT p.currency, COALESCE(ft.label, fc.label) AS fee, sum(a.amount) AS amount
          FROM finance_payments p JOIN finance_payment_allocations a ON a.payment_id=p.id JOIN finance_charges fc ON fc.id=a.charge_id
          LEFT JOIN fee_types ft ON ft.id=fc.fee_type_id
         WHERE p.school_id=:s AND p.cash_session_id=:cs AND NOT EXISTS (SELECT 1 FROM finance_payment_reversals r WHERE r.payment_id=p.id)
         GROUP BY p.currency, COALESCE(ft.label, fc.label) ORDER BY p.currency, sum(a.amount) DESC LIMIT 6"""), params).mappings().all()

    def count_finance_charges(self, params):
        return self.connection.execute(text(f"""SELECT count(*) FROM (SELECT fc.enrollment_id FROM finance_charges fc JOIN enrollments e ON e.id=fc.enrollment_id
        WHERE fc.school_id=:s AND fc.status='ACTIVE' AND fc.periodicity='MONTHLY' AND fc.due_date < CURRENT_DATE AND {still_owed('fc')} > 0
          AND e.status='VALIDATED' GROUP BY fc.enrollment_id HAVING count(*) >= 3) x"""), params).scalar_one()

    def select_students(self, params):
        return self.connection.execute(text("""SELECT trim(concat_ws(' ',s.last_name,s.middle_name,s.first_name)) AS name, c.label AS class_label, sec.code AS section
          FROM students s LEFT JOIN enrollments e ON e.student_id=s.id AND e.school_id=s.school_id
          LEFT JOIN academic_years y ON y.id=e.academic_year_id AND y.status='ACTIVE'
          LEFT JOIN school_classes c ON c.id=e.class_id LEFT JOIN school_sections sec ON sec.id=c.section_id
         WHERE s.school_id=:s AND s.id=:id ORDER BY (y.id IS NULL), e.created_at DESC LIMIT 1"""), params).mappings().first()
