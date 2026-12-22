from __future__ import annotations

from uuid import UUID
from fastapi import APIRouter, Depends, HTTPException

from edusync.adapters.postgres_alerts_admin import PostgresAlertsAdminDesk
from edusync.bootstrap.dependencies import get_services, require_school_actor
from edusync.bootstrap.services import AppServices
from edusync.shared.application.context import ActorContext

router = APIRouter(tags=["Supervision"])


def _params(actor: ActorContext):
    return {"s": str(actor.school_id), "u": str(actor.user_id), "caps": list(actor.permissions)}


@router.get("/supervision/incidents")
def incidents(state: str = "active", domain: str | None = None, severity: str | None = None,
              actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services)):
    if "notifications.internal.read" not in actor.permissions:
        raise HTTPException(403, "Votre compte ne peut pas consulter les alertes.")
    if state not in ("active", "resolved", "all"): raise HTTPException(422, "État invalide")
    p = {**_params(actor), "domain": domain, "severity": severity, "state": state}
    with services.tenant_db.tenant_transaction(school_id=actor.school_id, user_id=actor.user_id) as c:
        rows = PostgresAlertsAdminDesk(c).select_supervision_incidents(p)
        counts = PostgresAlertsAdminDesk(c).count_supervision_incidents(_params(actor))
    return {"items": [dict(r) for r in rows], "counts": dict(counts)}


def _transition(incident_id: UUID, actor: ActorContext, services: AppServices, action: str):
    p = {**_params(actor), "id": str(incident_id)}
    with services.tenant_db.tenant_transaction(school_id=actor.school_id, user_id=actor.user_id) as c:
        row = PostgresAlertsAdminDesk(c).select_supervision_incidents_2(p)
        if not row: raise HTTPException(404, "Alerte introuvable dans votre périmètre")
        if action == "ack":
            PostgresAlertsAdminDesk(c).update_supervision_incidents(p)
        elif action == "progress":
            PostgresAlertsAdminDesk(c).update_supervision_incidents_2(p)
        else:
            if row["condition_status"] == "OPEN": raise HTTPException(409, "L'anomalie existe encore : traitez-la avant de la fermer.")
            PostgresAlertsAdminDesk(c).update_supervision_incidents_3(p)
    return {"id": str(incident_id), "action": action}


@router.post("/supervision/incidents/{incident_id}/acknowledge")
def acknowledge(incident_id: UUID, actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services)):
    return _transition(incident_id, actor, services, "ack")

@router.post("/supervision/incidents/{incident_id}/start")
def start(incident_id: UUID, actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services)):
    return _transition(incident_id, actor, services, "progress")

@router.post("/supervision/incidents/{incident_id}/close")
def close(incident_id: UUID, actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services)):
    return _transition(incident_id, actor, services, "close")

@router.post("/supervision/evaluate")
def evaluate_now(actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services)):
    if "notifications.internal.configure" not in actor.permissions:
        raise HTTPException(403, "Évaluation réservée à la supervision de l'école")
    from edusync.modules.alerts.application.supervision import evaluate_school
    with services.tenant_db.tenant_transaction(school_id=actor.school_id, user_id=actor.user_id) as c:
        return evaluate_school(c, actor.school_id, services=services)
