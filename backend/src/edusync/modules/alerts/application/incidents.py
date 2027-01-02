"""The incidents as the leaders read and handle them."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any
from uuid import UUID

from edusync.modules.alerts.domain.supervision import READ, STATES, check_action
from edusync.modules.alerts.ports.alerts import IncidentDesk
from edusync.shared.application.context import ActorContext
from edusync.shared.application.errors import NotFound, Refused


@dataclass(slots=True)
class IncidentQueries:
    desk: IncidentDesk

    def list(self, actor: ActorContext, *, state: str, domain: str | None, severity: str | None) -> dict[str, Any]:
        if READ not in actor.permissions:
            raise Refused("Votre compte ne peut pas consulter les alertes.", 403)
        if state not in STATES:
            raise Refused("État invalide", 422)
        return {"items": self.desk.visible(state=state, domain=domain or None, severity=severity or None), "counts": self.desk.counts()}


@dataclass(slots=True)
class HandleIncident:
    desk: IncidentDesk

    def act(self, incident_id: UUID, action: str) -> None:
        incident = self.desk.locked(incident_id)
        if incident is None:
            raise NotFound("Alerte introuvable dans votre périmètre")
        check_action(incident, action)
        self.desk.record(incident_id, action)
