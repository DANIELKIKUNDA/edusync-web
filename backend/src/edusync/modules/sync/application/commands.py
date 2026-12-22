"""Write side of the synchronisation: devices and conflict arbitration."""
from __future__ import annotations

from uuid import UUID, uuid4

from edusync.modules.audit.domain.audit import AuditRecord
from edusync.modules.audit.ports.repositories import AuditRepository
from edusync.modules.sync.ports.desk import SyncDesk
from edusync.shared.application.context import ActorContext
from edusync.shared.application.errors import NotFound, Refused


def register_device(desk: SyncDesk, *, actor: ActorContext, label: str, platform: str) -> dict:
    device_id = uuid4()
    desk.insert_devices({"id": device_id, "sid": actor.school_id, "uid": actor.user_id, "l": label, "p": platform})
    return {"id": str(device_id), "status": "ACTIVE"}


def revoke_device(desk: SyncDesk, *, school_id: UUID, device_id: UUID) -> None:
    desk.update_devices({"id": device_id, "sid": school_id})


def resolve_conflict(desk: SyncDesk, audit: AuditRepository, *, actor: ActorContext, conflict_id: UUID, decision: str, note: str) -> dict:
    """An OPEN conflict is arbitrated once, and the decision is audited."""
    row = desk.select_sync_conflicts_2({"id": conflict_id, "sid": actor.school_id})
    if not row:
        raise NotFound("Conflit introuvable")
    if row.status!='OPEN':
        raise Refused("Ce conflit a déjà été arbitré")
    desk.update_sync_conflicts({"st": decision, "uid": actor.user_id, "note": note, "id": conflict_id, "sid": actor.school_id})
    audit.append(AuditRecord(action="sync.conflict.resolved", entity_type="sync_conflict", entity_id=conflict_id,
                             actor_user_id=actor.user_id, membership_id=actor.membership_id, school_id=actor.school_id,
                             source=actor.source, new_data={"status": decision, "aggregate_type": row.aggregate_type,
                                                            "aggregate_id": str(row.aggregate_id)},
                             reason=note, correlation_id=actor.correlation_id))
    return {"id": str(conflict_id), "status": decision}
