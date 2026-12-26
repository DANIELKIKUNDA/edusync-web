from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException

from edusync.adapters.postgres_alert_supervision import evaluate_school
from edusync.adapters.postgres_alerts_admin import PostgresIncidentDesk
from edusync.bootstrap.dependencies import get_services, require_school_actor
from edusync.bootstrap.services import AppServices
from edusync.modules.alerts.application.incidents import HandleIncident, IncidentQueries
from edusync.modules.alerts.domain.supervision import EVALUATE
from edusync.shared.application.context import ActorContext

router = APIRouter(tags=["Supervision"])


def _tx(services: AppServices, actor: ActorContext):
    return services.tenant_db.tenant_transaction(school_id=actor.school_id, user_id=actor.user_id)


@router.get("/supervision/incidents")
def incidents(state: str = "active", domain: str | None = None, severity: str | None = None,
              actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services)):
    with _tx(services, actor) as conn:
        return IncidentQueries(PostgresIncidentDesk(conn, actor)).list(actor, state=state, domain=domain, severity=severity)


def _act(incident_id: UUID, actor: ActorContext, services: AppServices, action: str, told: str):
    with _tx(services, actor) as conn:
        HandleIncident(PostgresIncidentDesk(conn, actor)).act(incident_id, action)
    return {"id": str(incident_id), "action": told}


@router.post("/supervision/incidents/{incident_id}/acknowledge")
def acknowledge(incident_id: UUID, actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services)):
    return _act(incident_id, actor, services, "acknowledge", "ack")


@router.post("/supervision/incidents/{incident_id}/start")
def start(incident_id: UUID, actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services)):
    return _act(incident_id, actor, services, "start", "progress")


@router.post("/supervision/incidents/{incident_id}/close")
def close(incident_id: UUID, actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services)):
    return _act(incident_id, actor, services, "close", "close")


@router.post("/supervision/evaluate")
def evaluate_now(actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services)):
    if EVALUATE not in actor.permissions:
        raise HTTPException(403, "Évaluation réservée à la supervision de l'école")
    with _tx(services, actor) as conn:
        return evaluate_school(conn, actor.school_id, services=services)
