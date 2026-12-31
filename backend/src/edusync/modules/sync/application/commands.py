"""Write side of the synchronisation: devices, what each installation keeps without network, conflict arbitration."""
from __future__ import annotations

from uuid import UUID, uuid4

from edusync.modules.audit.domain.audit import AuditRecord
from edusync.modules.audit.ports.repositories import AuditRepository
from edusync.modules.sync.domain.device_reports import DeviceReport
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


def report_device(desk: SyncDesk, *, actor: ActorContext, report: DeviceReport) -> dict:
    """The snapshot of ONE member's queue on ONE installation replaces the previous one. Only the caller's own queue:
    the user and the school come from the session, never from the device. A refusal missing from the snapshot was
    settled on the device (retried or set aside) and leaves the school's list."""
    params = {"sid": actor.school_id, "inst": report.installation_id, "uid": actor.user_id}
    device_id = report.device_id
    if device_id is not None and not desk.active_device({"id": device_id, "sid": actor.school_id}):
        device_id = None                          # a revoked or foreign device is not believed: the report still counts
    desk.save_device_report({**params, "dev": device_id, "label": report.label, "pending": report.pending,
                             "oldest": report.oldest_pending_at, "last_sync": report.last_sync_at})
    for refusal in report.refusals:
        desk.keep_refusal({**params, "key": refusal.operation_key, "label": refusal.label, "reason": refusal.reason,
                           "made_at": refusal.made_at})
    desk.settle_other_refusals({**params, "keys": [r.operation_key for r in report.refusals]})
    if device_id is not None:
        desk.touch_device({"id": device_id, "sid": actor.school_id})
    return {"installation_id": str(report.installation_id), "pending": report.pending, "refused": len(report.refusals),
            "device_authorized": device_id is not None}
