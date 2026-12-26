"""When the outside watchman must hear that the platform is ill: same delay as the incident e-mails. Pure rules, no clock."""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

IMPOSSIBLE_MEASURE: Mapping[str, Any] = {"components": [{"key": "api", "label": "Serveur d’application", "state": "DOWN",
                                                         "detail": "Mesure de santé impossible"}]}


@dataclass(slots=True)
class LifeSignal:
    """Kept in memory: a failure of the database must still be told."""
    interval: float
    delay: float
    down_since: dict[str, float] = field(default_factory=dict)
    last_sent: float = float("-inf")

    def failing(self, body: Mapping[str, Any], now: float) -> list[Mapping[str, Any]]:
        """Components « Hors service » continuously for at least the delay."""
        down = {c["key"]: c for c in body.get("components", []) if c.get("state") == "DOWN"}
        self.down_since = {key: self.down_since.get(key, now) for key in down}
        return [c for key, c in down.items() if now - self.down_since[key] >= self.delay]

    def too_early(self, now: float) -> bool:
        return now - self.last_sent < self.interval

    def sent(self, now: float) -> None:
        self.last_sent = now


def message(failed: list[Mapping[str, Any]]) -> str:
    return "\n".join(f"{c.get('label', c['key'])} : {c.get('detail', '')}"[:300] for c in failed)
