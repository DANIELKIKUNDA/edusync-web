"""Vigie EduSync: what is measured in each school, the book of incidents, and the pass that runs in the background."""
from __future__ import annotations

import json
import logging
import threading
import time
from datetime import date, datetime, timezone

from sqlalchemy import text

from edusync.adapters.charge_balance import still_owed
from edusync.adapters.postgres_pedagogy_assistant import assistant
from edusync.adapters.postgres_pedagogy_followup import teacher_reminders
from edusync.adapters.postgres_school_alerts import school_alerts
from edusync.adapters.postgres_school_modules import PostgresSchoolModules
from edusync.modules.alerts.application.supervision import SupervisionHandler
from edusync.modules.alerts.domain.supervision import SchoolFacts

log = logging.getLogger("edusync.supervision")
LOCK_KEY = 7_202_611_009
_started = False


class PostgresIncidentBook:
    def __init__(self, connection):
        self.connection = connection

    def facts(self, school_id):
        p, one = {"s": str(school_id)}, lambda sql: self.connection.execute(text(sql), {"s": str(school_id)}).mappings().one()
        return SchoolFacts(
            late_classes=self.connection.execute(text(f"""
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
    """), p).mappings().all(),
            forgotten_sessions=self.connection.execute(text("""SELECT cs.id,cs.opened_at,m.user_id,coalesce(nullif(trim(u.full_name),''),'Caissier') cashier
      FROM finance_cash_sessions cs JOIN school_memberships m ON m.id=cs.membership_id
      LEFT JOIN users u ON u.id=m.user_id
      WHERE cs.school_id=:s AND cs.status='OPEN' AND cs.opened_at < date_trunc('day',now())"""), p).mappings().all(),
            without_charges=one("""SELECT count(*)::int n FROM enrollments e WHERE e.school_id=:s AND e.status='VALIDATED'
      AND NOT EXISTS (SELECT 1 FROM finance_charges fc WHERE fc.school_id=e.school_id AND fc.enrollment_id=e.id AND fc.status='ACTIVE')""")["n"],
            waiting_dossiers=one("""SELECT count(*)::int n, min(created_at) oldest
      FROM enrollment_dossiers WHERE school_id=:s AND status='PENDING' AND created_at < now()-interval '48 hours'"""),
            unprinted_receipts=one("""SELECT count(*)::int n,
        count(*) FILTER (WHERE status='FAILED')::int failed,
        min(queued_at) FILTER (WHERE status='PENDING') oldest
      FROM finance_receipt_print_jobs WHERE school_id=:s AND
        (status='FAILED' OR (status='PENDING' AND queued_at < now()-interval '24 hours'))"""),
            failed_messages=one("""SELECT count(*)::int n, coalesce(sum(attempts),0)::int attempts
      FROM communication_deliveries WHERE school_id=:s AND status='FAILED' AND failed_at >= now()-interval '24 hours'"""),
            sync_conflicts=one("""SELECT count(*)::int n FROM sync_inbox
      WHERE school_id=:s AND status IN ('CONFLICT','REJECTED') AND received_at >= now()-interval '7 days'""")["n"],
            reversals=one("""SELECT count(*)::int n, coalesce(sum(amount),0) amount
      FROM finance_payment_reversals WHERE school_id=:s AND performed_at >= now()-interval '24 hours'"""))

    def open_incidents(self, school_id):
        return [dict(r) for r in self.connection.execute(text("SELECT * FROM supervision_incidents WHERE school_id=:s AND condition_status='OPEN' FOR UPDATE"), {"s": str(school_id)}).mappings()]

    def open(self, school_id, finding, now):
        return self.connection.execute(text("""INSERT INTO supervision_incidents(school_id,rule_code,fingerprint,domain,severity,title,summary,
              explanation,recommendation,metric_json,target_path,required_capability,scope_type,scope_value,opened_at,last_seen_at)
              VALUES(:s,:rule,:fp,:domain,:sev,:title,:summary,:ex,:rec,CAST(:metric AS jsonb),:target,:cap,:st,:sv,:now,:now) RETURNING id"""),
            {**_words(finding, now), "s": str(school_id), "rule": finding.rule, "fp": finding.fingerprint, "domain": finding.domain,
             "cap": finding.capability, "st": finding.scope_type, "sv": finding.scope_value}).scalar_one()

    def refresh(self, incident_id, finding, now):
        self.connection.execute(text("""UPDATE supervision_incidents SET last_seen_at=:now,severity=:sev,title=:title,summary=:summary,
              explanation=:ex,recommendation=:rec,metric_json=CAST(:metric AS jsonb),target_path=:target WHERE id=:id"""), {**_words(finding, now), "id": incident_id})

    def escalate(self, incident_id):
        self.connection.execute(text("UPDATE supervision_incidents SET severity='CRITICAL' WHERE id=:id"), {"id": incident_id})

    def reminded(self, incident_id, now):
        self.connection.execute(text("UPDATE supervision_incidents SET last_notified_at=:now,reminder_count=reminder_count+1 WHERE id=:id"), {"now": now, "id": incident_id})

    def resolve(self, incident_ids, now):
        for incident_id in incident_ids:
            self.connection.execute(text("""UPDATE supervision_incidents SET condition_status='RESOLVED',resolved_at=:now,
              response_status=CASE WHEN response_status='NEW' THEN 'CLOSED' ELSE response_status END,
              closed_at=CASE WHEN response_status='NEW' THEN :now ELSE closed_at END WHERE id=:id"""), {"now": now, "id": incident_id})


def _words(f, now):
    return {"now": now, "sev": f.severity, "title": f.title, "summary": f.summary, "ex": f.explanation, "rec": f.recommendation,
            "metric": json.dumps(f.metric), "target": f.target}


def evaluate_school(connection, school_id, *, services=None, now: datetime | None = None) -> dict:
    return SupervisionHandler(PostgresIncidentBook(connection), PostgresSchoolModules(connection), school_alerts(connection, services)).evaluate(school_id, now or datetime.now(timezone.utc))


def _pedagogy(services, school_id) -> tuple[int, int]:
    """V2 lots 3c and 4g: grade-entry reminders before a period ends, then the assistant (class ready, catch-up marks, lists not proclaimed)."""
    today = date.today()
    with services.tenant_db.tenant_transaction(school_id=school_id) as conn:
        reminded = teacher_reminders(conn, school_id).before_the_end(today)
    with services.tenant_db.tenant_transaction(school_id=school_id) as conn:
        return reminded, assistant(conn, school_id).run(today)


def evaluate_all(services) -> dict:
    # Session-level advisory lock stays held for the complete cross-school pass; multiple API replicas cannot race.
    with services.platform_db.engine.connect() as pc:
        if not pc.execute(text("SELECT pg_try_advisory_lock(:k)"), {"k": LOCK_KEY}).scalar():
            return {"skipped": True, "schools": 0}
        try:
            out = {"skipped": False, "schools": 0, "opened": 0, "notified": 0, "resolved": 0}
            for sid in pc.execute(text("SELECT id FROM schools WHERE status='ACTIVE' ORDER BY id")).scalars().all():
                try:
                    with services.tenant_db.tenant_transaction(school_id=sid) as conn:
                        r = evaluate_school(conn, sid, services=services)
                    out["schools"] += 1
                    for k in ("opened", "notified", "resolved"):
                        out[k] += r[k]
                except Exception:
                    log.exception("Vigie evaluation failed school=%s", sid)
                try:                                                   # only for schools with the pedagogy module
                    if pc.execute(text("""SELECT 1 FROM saas_entitlements WHERE school_id=:s AND module_code='ACADEMIC' AND status='ACTIVE'
                            AND starts_at<=now() AND (ends_at IS NULL OR ends_at>now())"""), {"s": str(sid)}).first():
                        reminded, told = _pedagogy(services, sid)
                        out["pedagogy_reminders"] = out.get("pedagogy_reminders", 0) + reminded
                        out["pedagogy_assistant"] = out.get("pedagogy_assistant", 0) + told
                except Exception:
                    log.exception("Pedagogy reminders failed school=%s", sid)
            return out
        finally:
            pc.execute(text("SELECT pg_advisory_unlock(:k)"), {"k": LOCK_KEY})


def start_supervision_loop(services) -> None:
    global _started
    if _started or not services.settings.supervision_enabled:
        return
    _started = True

    def loop():
        time.sleep(30)
        while True:
            try:
                evaluate_all(services)
            except Exception:
                log.exception("Vigie evaluation failed")
            time.sleep(max(300, services.settings.supervision_interval_seconds))
    threading.Thread(target=loop, name="edusync-vigie", daemon=True).start()
