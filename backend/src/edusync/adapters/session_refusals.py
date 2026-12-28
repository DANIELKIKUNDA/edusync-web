"""Counts of refused renewals by cause, in Redis like the other signals: by hour, kept 8 days, no person and no secret."""
from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone

from edusync.modules.iam.domain.session_refusal import Refusal

log = logging.getLogger("edusync.iam")
_PREFIX = "edusync:obs:sr:"
_TTL = 8 * 24 * 3600


class RedisRefusalJournal:
    def __init__(self, url: str, client=None):
        self._url, self._client = url, client

    def _redis(self):
        if self._client is None:
            import redis
            self._client = redis.Redis.from_url(self._url, decode_responses=True, socket_connect_timeout=1, socket_timeout=1)
        return self._client

    def note(self, refusal: Refusal, now: datetime | None = None) -> None:
        log.info("session.refused code=%s reason=%s", refusal.code.value, refusal.recorded_reason or "-")
        key = _PREFIX + (now or datetime.now(timezone.utc)).strftime("%Y%m%d%H")
        try:
            pipe = self._redis().pipeline(transaction=False)
            pipe.hincrby(key, refusal.code.value, 1)
            pipe.expire(key, _TTL)
            pipe.execute()
        except Exception:  # noqa: BLE001 — a count is never worth a refused answer
            log.debug("session.refused not counted")

    def counts(self, hours: int, now: datetime | None = None) -> dict[str, int] | None:
        now = now or datetime.now(timezone.utc)
        try:
            pipe = self._redis().pipeline(transaction=False)
            for i in range(hours):
                pipe.hgetall(_PREFIX + (now - timedelta(hours=i)).strftime("%Y%m%d%H"))
            total: dict[str, int] = {}
            for row in pipe.execute():
                for code, n in (row or {}).items():
                    total[code] = total.get(code, 0) + int(n)
            return total
        except Exception:  # noqa: BLE001 — the health screen reports, it never fails
            return None
