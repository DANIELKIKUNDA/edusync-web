"""SQL of supervision.py, moved out of the route (architecture of 20/12/2026)."""
from __future__ import annotations

from sqlalchemy import text
from edusync.adapters.charge_balance import still_owed



class PostgresAlertSupervisionDesk:
    def __init__(self, connection):
        self.connection = connection

    def select_enrollments(self, params):
        return self.connection.execute(text(f"""
      WITH enrolled AS (
        SELECT e.class_id, count(*)::int total
          FROM enrollments e WHERE e.school_id=:s AND e.status='VALIDATED' GROUP BY e.class_id
      ), late AS (
        SELECT e.class_id, fc.enrollment_id
          FROM finance_charges fc JOIN enrollments e ON e.id=fc.enrollment_id
         WHERE fc.school_id=:s AND e.status='VALIDATED' AND fc.status='ACTIVE'
           AND fc.periodicity='MONTHLY' AND fc.due_date<CURRENT_DATE AND {still_owed('fc')}>0
         GROUP BY e.class_id, fc.enrollment_id HAVING count(*)>=2
      )
      SELECT c.id, c.label, sec.code section_code, en.total, count(l.enrollment_id)::int late,
             round(100.0*count(l.enrollment_id)/greatest(en.total,1),1) rate
        FROM enrolled en JOIN school_classes c ON c.id=en.class_id
        LEFT JOIN school_sections sec ON sec.id=c.section_id LEFT JOIN late l ON l.class_id=en.class_id
       GROUP BY c.id,c.label,sec.code,en.total
      HAVING count(l.enrollment_id)>=3 AND 100.0*count(l.enrollment_id)/greatest(en.total,1)>=35
    """), params).mappings()

    def select_finance_cash_sessions(self, params):
        return self.connection.execute(text("""SELECT cs.id,cs.opened_at,m.user_id,coalesce(nullif(trim(u.full_name),''),'Caissier') cashier
      FROM finance_cash_sessions cs JOIN school_memberships m ON m.id=cs.membership_id
      LEFT JOIN users u ON u.id=m.user_id
      WHERE cs.school_id=:s AND cs.status='OPEN' AND cs.opened_at < date_trunc('day',now())"""), params).mappings()

    def count_enrollments(self, params):
        return self.connection.execute(text("""SELECT count(*)::int n FROM enrollments e WHERE e.school_id=:s AND e.status='VALIDATED'
      AND NOT EXISTS (SELECT 1 FROM finance_charges fc WHERE fc.school_id=e.school_id AND fc.enrollment_id=e.id AND fc.status='ACTIVE')"""), params).mappings().one()

    def count_enrollment_dossiers(self, params):
        return self.connection.execute(text("""SELECT count(*)::int n, min(created_at) oldest
      FROM enrollment_dossiers WHERE school_id=:s AND status='PENDING' AND created_at < now()-interval '48 hours'"""), params).mappings().one()

    def count_finance_receipt_print_jobs(self, params):
        return self.connection.execute(text("""SELECT count(*)::int n,
        count(*) FILTER (WHERE status='FAILED')::int failed,
        min(queued_at) FILTER (WHERE status='PENDING') oldest
      FROM finance_receipt_print_jobs WHERE school_id=:s AND
        (status='FAILED' OR (status='PENDING' AND queued_at < now()-interval '24 hours'))"""), params).mappings().one()

    def count_communication_deliveries(self, params):
        return self.connection.execute(text("""SELECT count(*)::int n, coalesce(sum(attempts),0)::int attempts
      FROM communication_deliveries WHERE school_id=:s AND status='FAILED' AND failed_at >= now()-interval '24 hours'"""), params).mappings().one()

    def count_sync_inbox(self, params):
        return self.connection.execute(text("""SELECT count(*)::int n FROM sync_inbox
      WHERE school_id=:s AND status IN ('CONFLICT','REJECTED') AND received_at >= now()-interval '7 days'"""), params).mappings().one()

    def count_finance_payment_reversals(self, params):
        return self.connection.execute(text("""SELECT count(*)::int n, coalesce(sum(amount),0) amount
      FROM finance_payment_reversals WHERE school_id=:s AND performed_at >= now()-interval '24 hours'"""), params).mappings().one()

    def select_supervision_incidents(self, params):
        return self.connection.execute(text("SELECT * FROM supervision_incidents WHERE school_id=:s AND condition_status='OPEN' FOR UPDATE"), params).mappings()

    def update_supervision_incidents(self, params):
        return self.connection.execute(text("""UPDATE supervision_incidents SET last_seen_at=:now,severity=:sev,title=:title,summary=:summary,
              explanation=:ex,recommendation=:rec,metric_json=CAST(:metric AS jsonb),target_path=:target WHERE id=:id"""), params)

    def update_supervision_incidents_2(self, params):
        return self.connection.execute(text("UPDATE supervision_incidents SET severity='CRITICAL' WHERE id=:id"), params)

    def insert_supervision_incidents(self, params):
        return self.connection.execute(text("""INSERT INTO supervision_incidents(school_id,rule_code,fingerprint,domain,severity,title,summary,
              explanation,recommendation,metric_json,target_path,required_capability,scope_type,scope_value,opened_at,last_seen_at)
              VALUES(:s,:rule,:fp,:domain,:sev,:title,:summary,:ex,:rec,CAST(:metric AS jsonb),:target,:cap,:st,:sv,:now,:now) RETURNING id"""), params).scalar_one()

    def update_supervision_incidents_3(self, params):
        return self.connection.execute(text("UPDATE supervision_incidents SET last_notified_at=:now,reminder_count=reminder_count+1 WHERE id=:id"), params)

    def update_supervision_incidents_4(self, params):
        return self.connection.execute(text("""UPDATE supervision_incidents SET condition_status='RESOLVED',resolved_at=:now,
              response_status=CASE WHEN response_status='NEW' THEN 'CLOSED' ELSE response_status END,
              closed_at=CASE WHEN response_status='NEW' THEN :now ELSE closed_at END WHERE id=:id"""), params)

    def select_evaluate_all(self, params):
        return self.connection.execute(text("SELECT pg_try_advisory_lock(:k)"), params).scalar()

    def select_schools(self):
        return self.connection.execute(text("SELECT id FROM schools WHERE status='ACTIVE' ORDER BY id"))

    def select_saas_entitlements(self, params):
        return self.connection.execute(text("""SELECT 1 FROM saas_entitlements WHERE school_id=:s AND module_code='ACADEMIC' AND status='ACTIVE'
                            AND starts_at<=now() AND (ends_at IS NULL OR ends_at>now())"""), params).first()

    def select_evaluate_all_2(self, params):
        return self.connection.execute(text("SELECT pg_advisory_unlock(:k)"), params)
