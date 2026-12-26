"""The report of the week / month in PostgreSQL: who reads it, how it leaves, and the automatic pass.

Safe by construction: one pass at a time across API processes (advisory lock), and idempotent messages per person and period.
"""
from __future__ import annotations

import logging
import threading
import time
from datetime import date, datetime
from types import SimpleNamespace
from uuid import NAMESPACE_URL, UUID, uuid5
from zoneinfo import ZoneInfo

from sqlalchemy import text

from edusync.adapters.postgres_authorization import PostgresAuthorizationRepository
from edusync.adapters.postgres_finance_recovery import PostgresFinanceRecoveryRepository
from edusync.adapters.postgres_repositories import PostgresMembershipRepository
from edusync.adapters.postgres_school_alerts import identities
from edusync.adapters.postgres_messaging import request_message
from edusync.modules.communications.domain.outbound import Attachment, Recipient
from edusync.adapters.postgres_school_identity import load_school_identity
from edusync.modules.finance_recovery.application.digest import DigestQuery, Letter
from edusync.modules.finance_recovery.application.digest_schedule import reports_to_send
from edusync.adapters.documents.recovery_digest import digest_pdf
from edusync.modules.finance_recovery.application.digest_send import READ, SendDigestHandler
from edusync.modules.finance_recovery.application.queries import RecoveryQueries
from edusync.shared.application.context import ActorContext
from edusync.shared.infrastructure.school_time import school_now

log = logging.getLogger("edusync.reports")
LOCK_KEY = 8_710_119_2026
_started = False


class PostgresReaderRoles:
    def __init__(self, conn):
        self.conn = conn

    def roles(self, membership_id):
        return [dict(r) for r in self.conn.execute(text("""SELECT r.code, r.kind, r.label, m.civility FROM rbac_assignments a JOIN rbac_roles r ON r.id=a.role_id
            JOIN school_memberships m ON m.id=a.membership_id WHERE a.membership_id=:m AND a.active"""), {"m": str(membership_id)}).mappings().all()]


def digest_query(conn, actor) -> DigestQuery:
    """The letter as this person is allowed to read it."""
    recovery = RecoveryQueries(PostgresFinanceRecoveryRepository(conn), actor.school_id, actor.scopes_for(READ))
    return DigestQuery(recovery, PostgresReaderRoles(conn), actor.membership_id, "finance.cash.other.read" in actor.permissions)


class PostgresLetterPost:
    """Each letter is read in the reader's own transaction, then sent in the sender's: no PDF is drawn while a connection waits."""

    def __init__(self, services, sender):
        self.services, self.sender, self.school_id = services, sender, sender.school_id

    def _tx(self, user_id):
        return self.services.tenant_db.tenant_transaction(school_id=self.school_id, user_id=user_id)

    def letterhead(self):
        with self._tx(self.sender.user_id) as conn:
            return load_school_identity(conn, self.school_id)

    def members(self):
        with self._tx(self.sender.user_id) as conn:
            rows = conn.execute(text("""SELECT DISTINCT m.id AS membership_id, m.user_id
                  FROM school_memberships m
                  JOIN rbac_assignments a ON a.membership_id=m.id AND a.school_id=m.school_id AND a.active
                       AND a.valid_from<=now() AND (a.valid_until IS NULL OR a.valid_until>now())
                  JOIN rbac_role_capabilities rc ON rc.role_id=a.role_id
                 WHERE m.school_id=:s AND m.active AND rc.capability_code=:read"""), {"s": str(self.school_id), "read": READ}).mappings().all()
            return [self._with_rights(conn, r) for r in rows]

    def _with_rights(self, conn, member):
        """The recipient's own rights, re-evaluated now (same rule as the signed document links)."""
        user_id, school_id = UUID(str(member["user_id"])), UUID(str(self.school_id))
        return ActorContext(user_id=user_id, school_id=school_id, membership_id=member["membership_id"],
                            permissions=PostgresMembershipRepository(conn).permissions(member["membership_id"]),
                            capability_scopes=PostgresAuthorizationRepository(conn).effective_capability_grants(user_id, school_id))

    def addresses(self, user_ids):
        return identities(self.services.platform_db, user_ids)

    def compose(self, reader, kind: str, as_of: date | None, currency: str) -> Letter:
        with self._tx(reader.user_id) as conn:
            return digest_query(conn, reader)(kind, as_of or school_now().date(), currency)

    def send(self, reader, *, name, email, subject, body, key, attachment) -> bool:
        to = Recipient("USER", uuid5(NAMESPACE_URL, f"{reader.user_id}:{self.school_id}"), name, email=email, user_id=reader.user_id)
        with self._tx(self.sender.user_id) as conn:
            res = request_message(conn, school_id=self.school_id, kind="REPORT", channels=["EMAIL", "PUSH"], subject=subject, body=body, link_path="/finance",
                                  idempotency_key=key, created_by=self.sender.user_id, recipients=[to], attachments=[Attachment(*attachment)])
        return not res.get("replayed")


class PostgresScheduledReports:
    def __init__(self, conn, school_id):
        self.conn, self.school_id = conn, str(school_id)

    def desks_of(self, day):
        row = self.conn.execute(text("""SELECT count(*) n, count(*) FILTER (WHERE status='OPEN') o FROM finance_cash_sessions
            WHERE school_id=:s AND business_date=:d"""), {"s": self.school_id, "d": day}).mappings().one()
        return row["n"], row["o"]

    def already_sent(self, kind, start):
        return self.conn.execute(text("""SELECT 1 FROM communication_messages WHERE school_id=:s AND kind='REPORT'
            AND idempotency_key LIKE :k LIMIT 1"""), {"s": self.school_id, "k": f"digest:{kind}:{start.isoformat()}:%"}).first() is not None


def run_school(services, school_id, now: datetime) -> list[str]:
    with services.tenant_db.tenant_transaction(school_id=school_id) as conn:
        kinds = reports_to_send(PostgresScheduledReports(conn, school_id), now)
    send = SendDigestHandler(PostgresLetterPost(services, SimpleNamespace(school_id=school_id, user_id=None)), digest_pdf)
    done = []
    for k in kinds:
        out = send(k, now.date(), "CDF")
        log.info("scheduled report %s school=%s sent=%s", k, school_id, len(out["sent"]))
        done.append(k)
    return done


def run_all(services, now: datetime | None = None) -> dict:
    now = now or datetime.now(ZoneInfo(getattr(services.settings, "school_timezone", "Africa/Lubumbashi")))
    with services.platform_db.engine.connect() as pc:
        if not pc.execute(text("SELECT pg_try_advisory_lock(:k)"), {"k": LOCK_KEY}).scalar():
            return {"skipped": True}
        try:
            schools = [r[0] for r in pc.execute(text("SELECT id FROM schools WHERE status='ACTIVE' ORDER BY id"))]
            out = {"skipped": False, "schools": len(schools), "sent": {}}
            for sid in schools:
                try:
                    done = run_school(services, sid, now)
                    if done:
                        out["sent"][str(sid)] = done
                except Exception:  # one school never blocks the others
                    log.exception("scheduled report failed school=%s", sid)
            return out
        finally:
            pc.execute(text("SELECT pg_advisory_unlock(:k)"), {"k": LOCK_KEY})


def start_report_loop(services) -> None:
    global _started
    if _started or not getattr(services.settings, "scheduled_reports_enabled", True):
        return
    _started = True

    def loop():
        time.sleep(90)
        while True:
            try:
                run_all(services)
            except Exception:
                log.exception("scheduled reports pass failed")
            time.sleep(600)
    threading.Thread(target=loop, name="edusync-reports", daemon=True).start()
