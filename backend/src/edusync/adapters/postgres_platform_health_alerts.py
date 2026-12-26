"""The platform alerts on PostgreSQL, and the background evaluator of each API process."""
from __future__ import annotations

import logging
import threading
import time
from datetime import datetime, timedelta, timezone

from sqlalchemy import text

from edusync.adapters.http_life_signal import http_watchman
from edusync.adapters.postgres_messaging import messages
from edusync.modules.platform_health.application.alerts import AlertMail, EvaluateAlertsHandler
from edusync.modules.platform_health.application.heartbeat import SendLifeSignalHandler
from edusync.modules.platform_health.domain.incidents import Incident, OnCall
from edusync.modules.platform_health.domain.life_signal import LifeSignal

log = logging.getLogger("edusync.alerts")
LOCK_KEY = 7_202_610_001          # pg_try_advisory_xact_lock key of the alert evaluator
_started = False


class PostgresIncidentBook:
    def __init__(self, connection):
        self.connection = connection

    def _run(self, sql, **params):
        return self.connection.execute(text(sql), params)

    @staticmethod
    def _incident(r):
        return Incident(r["id"], r["component_key"], r["component_label"], r["explain"], r["opened_at"], r["notified_at"])

    def reserve(self):
        return bool(self._run("SELECT pg_try_advisory_xact_lock(:k)", k=LOCK_KEY).scalar())

    def open_ones(self):
        return {r["component_key"]: self._incident(r) for r in self._run("SELECT * FROM platform_incidents WHERE resolved_at IS NULL FOR UPDATE").mappings()}

    def open(self, key, label, explain, now):
        return self._incident(self._run("""INSERT INTO platform_incidents(component_key, component_label, explain, opened_at, last_seen_at)
                    VALUES (:k, :l, :e, :t, :t) RETURNING *""", k=key, l=label, e=explain, t=now).mappings().one())

    def still_down(self, incident, now):
        self._run("UPDATE platform_incidents SET last_seen_at=:t, explain=:e WHERE id=:id", t=now, e=incident.explain, id=incident.id)

    def notified(self, incident, now):
        self._run("UPDATE platform_incidents SET notified_at=:t WHERE id=:id", t=now, id=incident.id)

    def resolved(self, incident, now):
        self._run("UPDATE platform_incidents SET resolved_at=:t WHERE id=:id", t=now, id=incident.id)

    def resolution_notified(self, incident, now):
        self._run("UPDATE platform_incidents SET resolution_notified_at=:t WHERE id=:id", t=now, id=incident.id)


class PostgresOnCallDirectory:
    def __init__(self, connection):
        self.connection = connection

    def managers(self):
        from edusync.bootstrap.dependencies import platform_account_suspended
        rows = self.connection.execute(text("""SELECT DISTINCT u.id, u.full_name, lower(u.email) AS email FROM users u
        JOIN rbac_assignments a ON a.user_id=u.id AND a.school_id IS NULL AND a.active
             AND a.valid_from<=now() AND (a.valid_until IS NULL OR a.valid_until>now())
        JOIN rbac_roles r ON r.id=a.role_id AND r.code='MANAGER_SYSTEME' AND r.status='ACTIVE'
        WHERE u.active AND u.email IS NOT NULL""")).mappings().all()
        return [OnCall(r["email"], r["full_name"], r["id"]) for r in rows if not platform_account_suspended(self.connection, r["id"])]

    def extra(self):
        return [OnCall(r["email"], r["label"]) for r in self.connection.execute(text("SELECT lower(email) AS email, label FROM platform_alert_recipients WHERE active")).mappings()]


def alert_mail(connection) -> AlertMail:
    return AlertMail(PostgresOnCallDirectory(connection), messages(connection))


def evaluate(services, *, body: dict | None = None, now: datetime | None = None) -> dict:
    from edusync.modules.platform_health.api.router import measure
    body = body or measure(services)
    with services.platform_db.platform_transaction() as conn:
        delay = timedelta(seconds=services.settings.platform_alert_delay_seconds)
        return EvaluateAlertsHandler(PostgresIncidentBook(conn), alert_mail(conn), delay).evaluate(body["components"], now or datetime.now(timezone.utc))


def start_alert_loop(services) -> None:
    """Background evaluator of this API process (daemon thread, one evaluation per interval). Never raises."""
    global _started
    if _started or not services.settings.platform_alerts_enabled:
        return
    _started = True

    def loop():
        time.sleep(15)
        from edusync.modules.platform_health.api.router import measure
        s = services.settings
        life = SendLifeSignalHandler(LifeSignal(s.heartbeat_interval_seconds, s.platform_alert_delay_seconds), http_watchman(s.heartbeat_url))
        while True:
            body = None
            try:
                body = measure(services)
                evaluate(services, body=body)
            except Exception:  # noqa: BLE001 — an evaluation failure is logged, the API keeps serving
                log.exception("platform alert evaluation failed")
            # External heartbeat (heartbeat.py): sent even when the database or the e-mails are down.
            life.beat(body, time.time())
            time.sleep(max(15, services.settings.platform_alert_interval_seconds))

    threading.Thread(target=loop, name="edusync-platform-alerts", daemon=True).start()
