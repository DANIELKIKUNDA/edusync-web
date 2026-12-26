"""The people, their inbox and the facts the alerts need; the phone and the e-mail go through the communications outbox —
the NotificationPolicy then decides per device / address / school settings."""
from __future__ import annotations

import logging
from uuid import NAMESPACE_URL, uuid5

from sqlalchemy import text

from edusync.adapters.charge_balance import still_owed
from edusync.modules.alerts.application.school_alerts import SchoolAlerts
from edusync.modules.alerts.domain.alerts import SUPERVISION
from edusync.adapters.postgres_messaging import request_message
from edusync.modules.communications.domain.outbound import Recipient
from edusync.shared.infrastructure.realtime import note_inbox_changed

log = logging.getLogger("edusync.alerts")

_PEOPLE = """
        SELECT DISTINCT a.user_id
          FROM rbac_assignments a
          JOIN rbac_role_capabilities rc ON rc.role_id=a.role_id AND rc.capability_code = ANY(CAST(:caps AS text[]))
          JOIN school_memberships m ON m.id=a.membership_id AND m.school_id=a.school_id AND m.active
         WHERE a.school_id=:s AND a.active AND a.valid_from<=now() AND (a.valid_until IS NULL OR a.valid_until>now())
           AND (CAST(:st AS text) IS NULL OR CAST(:sv AS text) IS NULL
                OR NOT EXISTS (SELECT 1 FROM rbac_assignment_scopes x WHERE x.assignment_id=a.id AND x.scope_type=:st)
                OR EXISTS (SELECT 1 FROM rbac_assignment_scopes x WHERE x.assignment_id=a.id AND x.scope_type=:st
                           AND upper(x.scope_value)=upper(:sv)))
    """
_SAME_MESSAGE = """SELECT 1 FROM notifications WHERE school_id=:s AND user_id=:u AND category=:c AND title=:t AND body=:b
                    AND created_at > now() - interval '1 day' LIMIT 1"""
_SAME_ANOMALY = """SELECT 1 FROM notifications WHERE school_id=:s AND user_id=:u AND category=:c
                    AND title=:t AND created_at>now()-interval '20 hours' LIMIT 1"""


def identities(platform_db, user_ids) -> dict[str, tuple[str | None, str | None]]:
    """user → (e-mail, name). users is readable by the tenant role only for the caller's own row: these come from the platform role."""
    if platform_db is None or not user_ids:
        return {}
    try:
        with platform_db.platform_transaction() as pc:
            return {str(r[0]): (r[1], r[2]) for r in pc.execute(text("""SELECT id, email, nullif(trim(full_name),'') FROM users
                WHERE id = ANY(CAST(:ids AS uuid[])) AND active"""), {"ids": [str(u) for u in user_ids]}).all()}
    except Exception:
        log.exception("alert recipients: identities unavailable")
        return {}


class PostgresAlertBox:
    def __init__(self, connection, platform_db=None):
        self.connection, self.platform_db = connection, platform_db

    def apart(self):
        return self.connection.begin_nested()

    def people(self, school_id, target):
        return self.connection.execute(text(_PEOPLE), {"caps": list(target.capabilities), "s": str(school_id), "st": target.scope_type, "sv": target.scope_value}).scalars().all()

    def already_told(self, school_id, user_id, alert):
        same = _SAME_ANOMALY if alert.target.category == SUPERVISION else _SAME_MESSAGE         # the figures of an anomaly change all day
        params = {"s": str(school_id), "u": str(user_id), "c": alert.target.category, "t": alert.title[:180], "b": alert.body[:2000]}
        return self.connection.execute(text(same), params).first() is not None

    def write(self, school_id, user_id, alert):
        self.connection.execute(text("""INSERT INTO notifications(school_id,user_id,category,severity,title,body,link_path)
                    VALUES(:s,:u,:c,:sev,:t,:b,:l)"""), {"s": str(school_id), "u": str(user_id), "c": alert.target.category, "sev": alert.severity,
                                                         "t": alert.title[:180], "b": alert.body[:2000], "l": alert.link_path})

    def send(self, school_id, user_ids, alert):
        who = identities(self.platform_db, user_ids) if alert.email else {}
        people = []
        for u in user_ids:
            email, name = who.get(str(u), (None, None))
            people.append(Recipient("USER", uuid5(NAMESPACE_URL, f"{u}:{school_id}"), name, email=email, user_id=u))
        request_message(self.connection, school_id=school_id, kind="ALERT", channels=["PUSH", "EMAIL"] if alert.email else ["PUSH"],
                        subject=alert.title[:120], body=alert.body[:2000 if alert.email else 240], link_path=alert.link_path,
                        idempotency_key=f"alert:{alert.dedupe_key}"[:180], created_by=alert.caused_by, recipients=people)
        for u in user_ids:
            note_inbox_changed(u, school_id)   # the bell rings right after the commit (live-changes middleware)


class PostgresBusinessFacts:
    def __init__(self, connection):
        self.connection = connection

    def receipts_of_session(self, school_id, session_id):
        return self.connection.execute(text("SELECT count(*) FROM finance_payments WHERE school_id=:s AND cash_session_id=:cs"), {"s": str(school_id), "cs": str(session_id)}).scalar_one()

    def fees_of_session(self, school_id, session_id):
        return self.connection.execute(text("""SELECT p.currency, COALESCE(ft.label, fc.label) AS fee, sum(a.amount) AS amount
          FROM finance_payments p JOIN finance_payment_allocations a ON a.payment_id=p.id JOIN finance_charges fc ON fc.id=a.charge_id
          LEFT JOIN fee_types ft ON ft.id=fc.fee_type_id
         WHERE p.school_id=:s AND p.cash_session_id=:cs AND NOT EXISTS (SELECT 1 FROM finance_payment_reversals r WHERE r.payment_id=p.id)
         GROUP BY p.currency, COALESCE(ft.label, fc.label) ORDER BY p.currency, sum(a.amount) DESC LIMIT 6"""), {"s": str(school_id), "cs": str(session_id)}).mappings().all()

    def pupils_three_months_late(self, school_id):
        return self.connection.execute(text(f"""SELECT count(*) FROM (SELECT fc.enrollment_id FROM finance_charges fc JOIN enrollments e ON e.id=fc.enrollment_id
        WHERE fc.school_id=:s AND fc.status='ACTIVE' AND fc.periodicity='MONTHLY' AND fc.due_date < CURRENT_DATE AND {still_owed('fc')} > 0
          AND e.status='VALIDATED' GROUP BY fc.enrollment_id HAVING count(*) >= 3) x"""), {"s": str(school_id)}).scalar_one()

    def pupil(self, school_id, student_id):
        return self.connection.execute(text("""SELECT trim(concat_ws(' ',s.last_name,s.middle_name,s.first_name)) AS name, c.label AS class_label, sec.code AS section
          FROM students s LEFT JOIN enrollments e ON e.student_id=s.id AND e.school_id=s.school_id
          LEFT JOIN academic_years y ON y.id=e.academic_year_id AND y.status='ACTIVE'
          LEFT JOIN school_classes c ON c.id=e.class_id LEFT JOIN school_sections sec ON sec.id=c.section_id
         WHERE s.school_id=:s AND s.id=:id ORDER BY (y.id IS NULL), e.created_at DESC LIMIT 1"""), {"s": str(school_id), "id": str(student_id)}).mappings().first()


def school_alerts(connection, services=None) -> SchoolAlerts:
    """The alerts of the school inside the caller's transaction (services: only needed for the e-mail addresses)."""
    return SchoolAlerts(PostgresAlertBox(connection, services.platform_db if services is not None else None), PostgresBusinessFacts(connection))
