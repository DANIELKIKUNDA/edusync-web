"""Signal de vie externe (owner, 2026-11-14): alerts that do NOT depend on the monitored server.

The incident e-mails of alerts.py leave from the server itself: if the VPS, PostgreSQL or the e-mail provider fail,
nobody is told. Here the API tells an external watchman, about once a minute, that everything is fine, or what has been
« Hors service » for longer than the alert delay. When the server, the network or the API stop, the signal stops and the
EXTERNAL service alerts the owner (e-mail, Telegram, SMS… configured there, not here).
"""
from __future__ import annotations

import logging
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from edusync.modules.platform_health.domain.life_signal import IMPOSSIBLE_MEASURE, LifeSignal, message
from edusync.modules.platform_health.ports.life_signal import OutsideWatchman

log = logging.getLogger("edusync.heartbeat")


@dataclass(slots=True)
class SendLifeSignalHandler:
    signal: LifeSignal
    watchman: OutsideWatchman | None

    def beat(self, body: Mapping[str, Any] | None, now: float) -> str:
        """One signal. Returns what was done: disabled / throttled / ok / fail / error. Never raises: the API keeps serving."""
        if self.watchman is None:
            return "disabled"
        failed = self.signal.failing(body or IMPOSSIBLE_MEASURE, now)
        if not failed and self.signal.too_early(now):
            return "throttled"
        try:
            if failed:
                self.watchman.in_trouble(message(failed))
            else:
                self.watchman.all_is_well()
        except Exception as exc:  # noqa: BLE001 — never the address in the logs
            log.warning("signal de vie externe non envoyé (%s)", type(exc).__name__)
            return "error"
        self.signal.sent(now)
        return "fail" if failed else "ok"
