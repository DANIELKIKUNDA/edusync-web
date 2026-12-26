"""An outage of the platform: one incident, one e-mail after the delay, one e-mail when it is over."""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, replace
from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import NAMESPACE_URL, UUID, uuid5


@dataclass(frozen=True, slots=True)
class Incident:
    id: UUID
    component_key: str
    component_label: str
    explain: str
    opened_at: datetime
    notified_at: datetime | None = None

    def seen(self, explain: str) -> Incident:
        return replace(self, explain=explain)

    def due(self, now: datetime, delay: timedelta) -> bool:
        return self.notified_at is None and now - self.opened_at >= delay

    @property
    def told(self) -> bool:
        """An incident nobody was told about is closed silently."""
        return self.notified_at is not None


@dataclass(frozen=True, slots=True)
class Letter:
    stage: str              # OPEN | RESOLVED
    subject: str
    body: str


def _when(moment: datetime) -> str:
    return f"{moment.astimezone(timezone.utc):%d/%m/%Y à %H:%M} UTC"


def outage_letter(i: Incident) -> Letter:
    return Letter("OPEN", f"[EduSync] Incident : {i.component_label} hors service",
                  f"Le service « {i.component_label} » est hors service depuis le {_when(i.opened_at)}.\nRaison mesurée : {i.explain}\n\n"
                  "Ouvrez EduSync → État du service pour le détail. Un second message sera envoyé à la résolution.")


def recovery_letter(i: Incident, resolved_at: datetime) -> Letter:
    minutes = int((resolved_at - i.opened_at).total_seconds() // 60)
    return Letter("RESOLVED", f"[EduSync] Résolu : {i.component_label}",
                  f"Le service « {i.component_label} » fonctionne de nouveau (incident ouvert le {_when(i.opened_at)}, durée : {minutes} min).")


TEST_LETTER = Letter("TEST", "[EduSync] Test des alertes", "Ceci est un test : si vous lisez ce message, les alertes de la plateforme EduSync vous parviennent.")


def down(components: list[Mapping[str, Any]]) -> dict[str, tuple[str, str]]:
    """Component → (label, measured reason)."""
    return {c["key"]: (c["label"], c["detail"][:500]) for c in components if c["state"] == "DOWN"}


@dataclass(frozen=True, slots=True)
class OnCall:
    """Every active Manager Système, plus the extra addresses a Manager added (no account)."""
    email: str
    name: str | None
    user_id: UUID | None = None

    @property
    def ref(self) -> UUID:
        return self.user_id or uuid5(NAMESPACE_URL, "alert:" + self.email)


def on_call(managers: list[OnCall], extra: list[OnCall]) -> list[OnCall]:
    """Each address once; a Manager's own account wins."""
    out: dict[str, OnCall] = {}
    for person in (*managers, *extra):
        out.setdefault(person.email, person)
    return list(out.values())
