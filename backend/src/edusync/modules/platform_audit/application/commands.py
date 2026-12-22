"""Write side of the platform audit log: an export is itself audited (once)."""
from __future__ import annotations

from datetime import datetime

from edusync.adapters.postgres_platform_audit import PostgresPlatformAuditDesk
from edusync.modules.audit.domain.audit import AuditRecord
from edusync.modules.audit.ports.repositories import AuditRepository
from edusync.modules.platform_audit.application.queries import EXPORT_MAX_DAYS, EXPORT_MAX_ROWS
from edusync.shared.application.context import ActorContext
from edusync.shared.application.errors import Refused


def export_rows(desk: PostgresPlatformAuditDesk, audit: AuditRepository, actor: ActorContext, params: dict) -> list:
    """The whole filtered set, bounded in period and rows, and the export recorded in the audit trail."""
    if not params["dfrom"]:
        raise Refused("Indiquez une date de début pour exporter", 422)
    end = params["dto"] or datetime.now(params["dfrom"].tzinfo)
    if (end - params["dfrom"]).days > EXPORT_MAX_DAYS:
        raise Refused(f"Période trop longue : {EXPORT_MAX_DAYS} jours au maximum par export", 422)
    params = {**params, "lim": EXPORT_MAX_ROWS + 1}
    rows = desk.select_audit_export(params)
    if len(rows) > EXPORT_MAX_ROWS:
        raise Refused(f"Plus de {EXPORT_MAX_ROWS} lignes : affinez les filtres", 422)
    audit.append(AuditRecord(
        action="PLATFORM_AUDIT_EXPORTED", entity_type="AuditLog", entity_id=None, actor_user_id=actor.user_id, school_id=None,
        source=actor.source, correlation_id=actor.correlation_id,
        new_data={"rows": len(rows), "filters": {k: (str(v) if v is not None else None) for k, v in params.items() if k != "lim"}}))
    return rows
