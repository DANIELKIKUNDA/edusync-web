"""The deadlines of the subscriptions on PostgreSQL, and the loop that looks at them every 15 minutes."""
from __future__ import annotations

import logging
import threading
import time
from datetime import date

from sqlalchemy import text

from edusync.adapters.postgres_subscription_renewal import run_renewals
from edusync.modules.subscriptions.application.lifecycle import DeadlinesHandler

log = logging.getLogger("edusync.subscriptions")
LOCK_KEY = 8_311_202_611
_started = False


class PostgresDeadlineBook:
    def __init__(self, connection):
        self.connection = connection

    def _run(self, sql: str, **params):
        return self.connection.execute(text(sql), params)

    def take_turn(self) -> bool:
        return bool(self._run("SELECT pg_try_advisory_xact_lock(:key)", key=LOCK_KEY).scalar())

    def mark_overdue(self, today):
        return len(self._run("""UPDATE saas_invoices SET status='OVERDUE',version=version+1,updated_at=now()
            WHERE status='ISSUED' AND paid_total=0 AND due_at::date<:today RETURNING id""", today=today).all())

    def expire_payments(self):
        return len(self._run("""UPDATE saas_payments SET status='EXPIRED',failure_code='TIMEOUT',
            failure_message='Délai de confirmation dépassé',last_provider_update_at=now(),version=version+1,updated_at=now()
            WHERE status IN ('CREATED','PENDING') AND expires_at IS NOT NULL AND expires_at<now() RETURNING id""").all())

    def running_subscriptions(self):
        return self._run("""SELECT id,school_id,status,current_period_end,grace_days,version
            FROM saas_subscriptions WHERE status NOT IN ('CANCELLED','EXPIRED','SUSPENDED') FOR UPDATE""").mappings().all()

    def move(self, subscription, status, *, modules_status, keep_open, reason):
        self._run("""UPDATE saas_subscriptions SET status=:status,version=version+1,updated_at=now()
                WHERE id=:id AND version=:version""", status=status, id=subscription["id"], version=subscription["version"])
        self._run("""UPDATE saas_entitlements SET status=:status,ends_at=CASE WHEN :keep THEN NULL ELSE ends_at END,version=version+1,updated_at=now(),
                reason=:reason WHERE subscription_id=:id AND status IN ('ACTIVE','SUSPENDED')""", status=modules_status, keep=keep_open, reason=reason, id=subscription["id"])
        self._run("""INSERT INTO saas_subscription_events(subscription_id,school_id,from_status,to_status,reason)
                VALUES(:id,:school,:old,:new,:reason)""", id=subscription["id"], school=subscription["school_id"], old=subscription["status"], new=status, reason=reason)


def run_once(services, *, today: date | None = None) -> dict:
    with services.platform_db.platform_transaction() as conn:
        return DeadlinesHandler(PostgresDeadlineBook(conn), services.settings.subscription_blocking).run(today or date.today())


def start_billing_loop(services) -> None:
    global _started
    if _started:
        return
    _started = True

    def loop() -> None:
        time.sleep(120)
        while True:
            for work in (run_once, run_renewals):
                try:
                    work(services)
                except Exception:  # one pass must never stop the API, nor the other one
                    log.exception("commercial subscription pass failed: %s", work.__name__)
            time.sleep(900)

    threading.Thread(target=loop, name="edusync-subscriptions", daemon=True).start()
