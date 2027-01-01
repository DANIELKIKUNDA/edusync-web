"""Write side of the synchronisation: devices, what each installation keeps without network, conflict arbitration."""
from __future__ import annotations

from uuid import UUID, uuid4

from edusync.modules.audit.domain.audit import AuditRecord
from edusync.modules.audit.ports.repositories import AuditRepository
from edusync.modules.sync.domain.device_reports import DeviceReport
from edusync.modules.sync.ports.desk import DeviceAlerts, SyncDesk
from edusync.shared.application.context import ActorContext
from edusync.shared.application.errors import NotFound, Refused


def register_device(desk: SyncDesk, *, actor: ActorContext, label: str, platform: str) -> dict:
    device_id = uuid4()
    desk.insert_devices({"id": device_id, "sid": actor.school_id, "uid": actor.user_id, "l": label, "p": platform})
    return {"id": str(device_id), "status": "ACTIVE"}


def revoke_device(desk: SyncDesk, *, school_id: UUID, device_id: UUID, audit: AuditRepository | None = None,
                  actor: ActorContext | None = None) -> None:
    """The device is no longer trusted, and every installation linked to it loses the link (31/12/2026: audited)."""
    desk.update_devices({"id": device_id, "sid": school_id})
    desk.unlink_device({"id": device_id, "sid": school_id})
    if audit is not None and actor is not None:
        audit.append(AuditRecord(action="sync.device.revoked", entity_type="device", entity_id=device_id, actor_user_id=actor.user_id,
                                 membership_id=actor.membership_id, school_id=school_id, source=actor.source, new_data={"revoked": True},
                                 correlation_id=actor.correlation_id))


OFFLINE_CASH = "finance.checkout.offline_cash"


def authorize_installation(desk: SyncDesk, audit: AuditRepository, *, actor: ActorContext, installation_id: UUID, user_id: UUID) -> dict:
    """Authorizes, from the school's desk, the installation a member already uses (owner, 31/12/2026, pattern of the
    remote device management of the big cash-register systems): nobody has to take the cashier's phone. Idempotent:
    an installation already linked to an active device keeps it. Audited."""
    params = {"sid": actor.school_id, "inst": installation_id, "uid": user_id}
    row = desk.installation_report(params)
    if not row:
        raise NotFound("Cet appareil n’a pas encore donné de nouvelles à l’école")
    if row.device_id and row.authorized:
        return {"device_id": str(row.device_id), "status": "ACTIVE", "already": True}
    device_id = uuid4()
    desk.insert_devices({"id": device_id, "sid": actor.school_id, "uid": user_id, "l": row.label, "p": "WEB"})
    desk.link_device({**params, "dev": device_id})
    audit.append(AuditRecord(action="sync.device.authorized", entity_type="device", entity_id=device_id, actor_user_id=actor.user_id,
                             membership_id=actor.membership_id, school_id=actor.school_id, source=actor.source,
                             new_data={"installation_id": str(installation_id), "member_user_id": str(user_id), "label": row.label},
                             correlation_id=actor.correlation_id))
    return {"device_id": str(device_id), "status": "ACTIVE", "already": False}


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


def report_device(desk: SyncDesk, *, actor: ActorContext, report: DeviceReport, alerts: DeviceAlerts | None = None) -> dict:
    """The snapshot of ONE member's queue on ONE installation replaces the previous one. Only the caller's own queue:
    the user and the school come from the session, never from the device. A refusal missing from the snapshot was
    settled on the device (retried or set aside) and leaves the school's list."""
    params = {"sid": actor.school_id, "inst": report.installation_id, "uid": actor.user_id}
    linked = desk.linked_device(params)
    device_id = report.device_id or (linked.device_id if linked else None)     # authorized from the desk: the link is the server's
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
    elif alerts is not None and OFFLINE_CASH in actor.permissions:
        # who collects cash without network on a device the school did not authorize: told once to those who authorize
        alerts.device_to_authorize(actor.school_id, installation_id=report.installation_id, user_id=actor.user_id,
                                   label=report.label, by=actor.user_id)
    return {"installation_id": str(report.installation_id), "pending": report.pending, "refused": len(report.refusals),
            "device_authorized": device_id is not None, "device_id": str(device_id) if device_id else None}


def ask_device_authorization(desk: SyncDesk, alerts: DeviceAlerts, *, actor: ActorContext, installation_id: UUID, label: str, day: str) -> dict:
    """A member who collects cash without network asks, from this device, that the school authorize it (01/01/2027). The
    user and the school come from the session; the request goes to whoever may authorize devices, at most once a day."""
    if OFFLINE_CASH not in actor.permissions:
        raise Refused("Seul un membre qui encaisse sans internet demande l’autorisation de son appareil.")
    label = (label or "").strip()[:80] or "Appareil"
    params = {"sid": actor.school_id, "inst": installation_id, "uid": actor.user_id}
    linked = desk.linked_device(params)
    if linked and desk.active_device({"id": linked.device_id, "sid": actor.school_id}):
        return {"authorized": True, "told": 0}
    told = alerts.authorization_asked(actor.school_id, installation_id=installation_id, user_id=actor.user_id, label=label, day=day, by=actor.user_id)
    return {"authorized": False, "told": told}
