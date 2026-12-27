"""The alerts of the organisations on PostgreSQL: the daily watch (written by the server alone), the page of each person, the
phones. The same daily pass runs in every server process; the database lets only one do it."""
from __future__ import annotations

import logging
import threading
import time
from dataclasses import replace
from datetime import timedelta
from uuid import uuid4

from sqlalchemy import text

from edusync.adapters.organisation_figures_read_model import PostgresSchoolCounts
from edusync.adapters.organisation_life_read_model import PostgresSchoolLives
from edusync.adapters.organisation_money_read_model import PostgresSchoolAccounts
from edusync.adapters.organisation_read_model import PostgresOrganisationAccess, PostgresPortfolio, organisation_access
from edusync.modules.organisations.application.watch import WatchHandler
from edusync.modules.organisations.domain.figures import READ
from edusync.modules.organisations.domain.followup import Signal
from edusync.modules.organisations.domain.signals import Before
from edusync.modules.organisations.ports.watch import Told
from edusync.shared.infrastructure.school_time import school_now, school_time

log = logging.getLogger("edusync.organisation_watch")
_SIGNAL = "g.id,g.school_id,g.kind,g.level,g.measure,g.title,g.body,g.first_on,g.last_on,g.told_on,g.told_level,g.told_measure,g.settled_on"
_started = False


def _signal(r) -> Signal:
    return Signal(r["school_id"], r["kind"], r["level"], float(r["measure"]), r["title"], r["body"], r["first_on"], r["last_on"], r["told_on"], r["told_level"], float(r["told_measure"]),
                  r["settled_on"], r["id"])


class _Desk:
    def __init__(self, connection):
        self.connection = connection

    def _run(self, sql: str, **params):
        return self.connection.execute(text(sql), params)


class PostgresWatchBook(_Desk):
    def __init__(self, connection, organisation_id):
        super().__init__(connection)
        self.o = str(organisation_id)
        self.organisation_id = organisation_id

    def take_day(self, today):
        return self._run("INSERT INTO organisation_watch_days(organisation_id,day) VALUES(:o,:d) ON CONFLICT DO NOTHING", o=self.o, d=today).rowcount == 1

    def policy(self):
        return PostgresOrganisationAccess(self.connection).policy(self.organisation_id)

    def before(self, today):
        """The day closest to a month ago, between three and six weeks back."""
        rows = self._run("""SELECT DISTINCT ON (school_id) school_id,school_year,pupils,unpaid FROM organisation_measures WHERE organisation_id=:o AND day BETWEEN :a AND :b
                             ORDER BY school_id,abs(day-CAST(:m AS date)),day""", o=self.o, a=today - timedelta(days=42), b=today - timedelta(days=21), m=today - timedelta(days=30)).mappings()
        return {r["school_id"]: Before(r["school_year"], r["pupils"], None if r["unpaid"] is None else float(r["unpaid"])) for r in rows}

    def measure(self, schools, today):
        for s in schools:
            if s.figures.state == READ:
                self._run("""INSERT INTO organisation_measures(organisation_id,school_id,day,school_year,pupils,unpaid) VALUES(:o,:s,:d,:y,:p,:u)
                             ON CONFLICT(organisation_id,school_id,day) DO NOTHING""", o=self.o, s=s.id, d=today, y=s.figures.year, p=s.pupils, u=s.unpaid)

    def open_signals(self):
        return [_signal(r) for r in self._run(f"SELECT {_SIGNAL} FROM organisation_signals g WHERE g.organisation_id=:o AND g.settled_on IS NULL ORDER BY g.first_on,g.id", o=self.o).mappings()]

    def keep(self, signals):
        for s in (replace(x, id=x.id or uuid4()) for x in signals):
            self._run("""INSERT INTO organisation_signals(id,organisation_id,school_id,kind,level,measure,title,body,first_on,last_on,told_on,told_level,told_measure,settled_on)
                         VALUES(:id,:o,:school_id,:kind,:level,:measure,:title,:body,:first_on,:last_on,:told_on,:told_level,:told_measure,:settled_on)
                         ON CONFLICT(id) DO UPDATE SET level=:level,measure=:measure,title=:title,body=:body,last_on=:last_on,told_on=:told_on,told_level=:told_level,
                           told_measure=:told_measure,settled_on=:settled_on""", o=self.o, **{k: getattr(s, k) for k in s.__slots__})

    def people(self):
        access = organisation_access(self.connection)
        ids = self._run("SELECT user_id FROM organisation_members WHERE organisation_id=:o AND withdrawn_at IS NULL ORDER BY added_at,user_id", o=self.o).scalars().all()
        return [actor for actor in (access.actor(self.organisation_id, u) for u in ids) if actor]

    def ring(self, user_id, words):
        self._run("INSERT INTO organisation_rings(organisation_id,user_id,words) VALUES(:o,:u,:w)", o=self.o, u=user_id, w=words)


class PostgresSignalDesk(_Desk):
    """The page of a person, and its phone."""
    def told(self, organisation_id, user_id):
        r = self._run("""SELECT (SELECT max(ran_at) FROM organisation_watch_days WHERE organisation_id=:o) AS checked_at,
                                (SELECT seen_at FROM organisation_signal_reads WHERE organisation_id=:o AND user_id=:u) AS seen_at""", o=organisation_id, u=user_id).mappings().one()
        return Told(school_time(r["checked_at"]), school_time(r["seen_at"]))

    def recent(self, organisation_id, settled_since):
        rows = self._run(f"""SELECT {_SIGNAL},s.name FROM organisation_signals g JOIN schools s ON s.id=g.school_id
                               JOIN organisation_schools l ON l.school_id=g.school_id AND l.organisation_id=g.organisation_id AND l.detached_at IS NULL
                              WHERE g.organisation_id=:o AND (g.settled_on IS NULL OR g.settled_on>=:d) ORDER BY g.first_on,g.id""", o=organisation_id, d=settled_since).mappings()
        return [(_signal(r), r["name"]) for r in rows]

    def opened(self, organisation_id, user_id):
        self._run("INSERT INTO organisation_signal_reads(organisation_id,user_id) VALUES(:o,:u) ON CONFLICT(organisation_id,user_id) DO UPDATE SET seen_at=now()", o=organisation_id, u=user_id)

    def keep_device(self, session_id, fingerprint, seal):
        self._run("UPDATE organisation_devices SET revoked_at=now(),revoked_reason='REPLACED' WHERE (token_hash=:h OR session_id=:s) AND revoked_at IS NULL", h=fingerprint, s=session_id)
        device_id = str(uuid4())
        self._run("INSERT INTO organisation_devices(id,session_id,token_hash,token_ciphertext) VALUES(:i,:s,:h,:c)", i=device_id, s=session_id, h=fingerprint, c=seal(device_id))

    def silence_devices(self, session_id):
        self._run("UPDATE organisation_devices SET revoked_at=now(),revoked_reason='PERSON' WHERE session_id=:s AND revoked_at IS NULL", s=session_id)


def watch_all(services, now=None) -> dict[str, int]:
    """Every organisation that has not been looked at today. One in trouble is tried again at the next pass, alone."""
    now, rung = now or school_now(), {}
    with services.platform_db.platform_transaction() as conn:
        waiting = conn.execute(text("""SELECT o.id FROM organisations o WHERE o.status='ACTIVE'
            AND NOT EXISTS (SELECT 1 FROM organisation_watch_days d WHERE d.organisation_id=o.id AND d.day=:d) ORDER BY o.id"""), {"d": now.date()}).scalars().all()
    for organisation_id in waiting:
        try:
            with services.platform_db.platform_transaction() as conn:
                handler = WatchHandler(PostgresWatchBook(conn, organisation_id), PostgresPortfolio(conn), PostgresSchoolCounts(services.tenant_db),
                                       PostgresSchoolAccounts(services.tenant_db), PostgresSchoolLives(services.tenant_db))
                told = handler(organisation_id, now)
            if told is not None:
                rung[str(organisation_id)] = told
                log.info("organisation watched organisation=%s rung=%s", organisation_id, told)
        except Exception:  # noqa: BLE001
            log.exception("organisation watch failed organisation=%s", organisation_id)
    return rung


def start_watch_loop(services) -> None:
    global _started
    if _started or not getattr(services.settings, "scheduled_reports_enabled", True):
        return
    _started = True

    def loop():
        time.sleep(120)
        while True:
            try:
                watch_all(services)
            except Exception:  # noqa: BLE001 — looked at again at the next pass
                log.exception("organisation watch pass failed")
            time.sleep(900)
    threading.Thread(target=loop, name="edusync-organisation-watch", daemon=True).start()
