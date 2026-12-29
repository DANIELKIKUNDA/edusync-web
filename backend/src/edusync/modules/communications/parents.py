"""The parents' notices inside the communications worker: reads what the school recorded, writes the notices, rings the phones."""
from __future__ import annotations

import asyncio
import logging
from contextlib import contextmanager

from edusync.adapters.postgres_parent_notices import PostgresNoticeWork
from edusync.adapters.postgres_parent_reminders import PostgresReminderWork
from edusync.modules.parents.application.notices import collect, deliver_one
from edusync.modules.parents.application.reminders import remind
from edusync.modules.parents.domain.alert import Alert
from edusync.shared.infrastructure.school_time import school_now
from edusync.shared.messaging import ports
from edusync.shared.messaging.factory import build_push_provider
from edusync.shared.messaging.sealing import PUSH_TOKEN, cipher

AT_ONCE = 40          # then the other messages of the worker have their turn
log = logging.getLogger("edusync.communications_worker")


class _EachStepApart:
    """Every step in its own short transaction: a slow provider never holds a row nor a connection."""
    def __init__(self, engine):
        self.engine = engine

    @contextmanager
    def _work(self):
        with self.engine.begin() as conn:
            yield PostgresNoticeWork(conn)

    def __getattr__(self, name):
        def step(*args, **kwargs):
            with self._work() as work:
                return getattr(work, name)(*args, **kwargs)
        return step


def remind_schools(engine, now=None) -> int:
    """One school, one transaction: a school that fails never silences the others."""
    now, told = now or school_now(), 0
    with engine.begin() as conn:
        waiting = PostgresReminderWork(conn).waiting(now)
    for school_id in waiting:
        try:
            with engine.begin() as conn:
                told += remind(PostgresReminderWork(conn), school_id, now)
        except Exception as e:  # noqa: BLE001 — tried again at the next turn
            log.warning("parent reminders failed school=%s error=%s", school_id, type(e).__name__)
    return told


def tell_parents(cfg, engine) -> int:
    with engine.begin() as conn:
        collect(PostgresNoticeWork(conn))
    remind_schools(engine)
    provider = build_push_provider(cfg)
    if provider is None:          # not configured here: the notices wait, the application still shows the news
        return 0
    box = cipher(cfg, PUSH_TOKEN)

    def send(device_id: str, sealed: str, notice_id: str, alert: Alert) -> str:
        try:
            token = box.decrypt(sealed, owner=device_id)
            result = asyncio.run(provider.send_push(token=token, title=alert.title[:120], body=alert.text, link=alert.link, data={"notice_id": notice_id, "urgent": "1"}))
        except Exception as e:  # noqa: BLE001 — never the token nor the provider's words in the log
            log.warning("parent push failed error=%s", type(e).__name__)
            return ports.RETRYABLE
        return result.outcome

    queue, rung = _EachStepApart(engine), 0
    while rung < AT_ONCE and deliver_one(queue, send):
        rung += 1
    return rung
