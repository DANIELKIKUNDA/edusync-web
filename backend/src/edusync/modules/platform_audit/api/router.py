"""Plateforme EduSync — audit log: search, filters, detail (before/after), CSV export (N1 certification 2026-10,
Journal d'audit lot 2026-10).

The audit trail is append-only (trigger trg_audit_no_update; UPDATE/DELETE revoked from the platform role): this module
only reads. Reading requires platform.audit.read; exporting requires platform.audit.export and is itself audited (once,
never re-audited). Quick categories are derived from the stored data only: failures (result <> SUCCESS), security
(events recorded on entity_type UserSecurity), platform (school_id NULL), schools (school_id NOT NULL).
Values of sensitive keys are masked at rendering (defence in depth: the writers already never store secrets).
No retention policy is defined for the audit trail: nothing is purged.
"""
from __future__ import annotations

import csv
import io
from datetime import datetime
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse

from edusync.adapters.postgres_platform_audit import PostgresPlatformJournal
from edusync.adapters.postgres_repositories import PostgresAuditRepository
from edusync.bootstrap.dependencies import get_services, require_platform_actor
from edusync.bootstrap.services import AppServices
from edusync.modules.platform_audit.application.commands import ExportJournalHandler
from edusync.modules.platform_audit.application.queries import PlatformJournalQueries
from edusync.modules.platform_audit.domain.journal import filters as _filters
from edusync.shared.application.context import ActorContext
from edusync.shared.application.errors import NotFound, Refused

router = APIRouter(tags=["Plateforme EduSync — audit"])


def _http(e: Exception) -> HTTPException:
    return HTTPException(404 if isinstance(e, NotFound) else e.status, str(e))


@router.get("")
def audit_log(action: str | None = Query(None, max_length=96), school: str | None = Query(None, max_length=64),
              scope: str | None = None, actor: str | None = Query(None, max_length=120), result: str | None = None,
              date_from: str | None = None, date_to: str | None = None, correlation_id: UUID | None = None,
              entity_id: UUID | None = None, q: str | None = Query(None, max_length=120), limit: int = 50,
              cursor_at: str | None = None, cursor_id: UUID | None = None, category: str | None = None, sort: str = "newest",
              actor_ctx: ActorContext = Depends(require_platform_actor), services: AppServices = Depends(get_services)):
    """One page, server-side (keyset on occurred_at, id), newest first by default; one query for the page (authors and
    schools joined, no query per row)."""
    actor_ctx.require("platform.audit.read")
    limit = max(1, min(limit, 100))
    try:
        params = _filters(action, school, scope, actor, result, date_from, date_to, correlation_id, entity_id, q, category)
        with services.platform_db.platform_transaction() as c:
            return PlatformJournalQueries(PostgresPlatformJournal(c)).page(params, limit=limit, cursor_at=cursor_at, cursor_id=cursor_id, sort=sort)
    except Refused as e:
        raise _http(e) from e


@router.get("/export.csv")
def audit_export(action: str | None = Query(None, max_length=96), school: str | None = Query(None, max_length=64),
                 scope: str | None = None, actor: str | None = Query(None, max_length=120), result: str | None = None,
                 date_from: str | None = None, date_to: str | None = None, correlation_id: UUID | None = None,
                 entity_id: UUID | None = None, q: str | None = Query(None, max_length=120), category: str | None = None,
                 actor_ctx: ActorContext = Depends(require_platform_actor), services: AppServices = Depends(get_services)):
    """CSV export of the whole filtered set (not the displayed page): same filters as the list, produced server-side,
    UTF-8 with BOM, formula-injection safe, bounded (period and rows: EXPORT_MAX_ROWS), audited once (PLATFORM_AUDIT_EXPORTED)."""
    actor_ctx.require("platform.audit.export")
    try:
        params = _filters(action, school, scope, actor, result, date_from, date_to, correlation_id, entity_id, q, category)
        with services.platform_db.platform_transaction() as c:
            rows = ExportJournalHandler(PostgresPlatformJournal(c), PostgresAuditRepository(c), actor_ctx).export(params)
    except Refused as e:
        raise _http(e) from e

    def safe(v):
        s = "" if v is None else str(v)
        return "'" + s if s[:1] in ("=", "+", "-", "@", "\t", "\r") else s

    def stream():   # written in chunks: the file is never built in one block, nor in the browser
        buf = io.StringIO()
        w = csv.writer(buf, delimiter=";")
        buf.write("\ufeff")
        w.writerow(["Date (UTC)", "École", "Auteur", "Action", "Objet", "Identifiant objet", "Résultat", "Origine", "Motif", "Corrélation"])
        for i, r in enumerate(rows, 1):
            w.writerow([safe(x.isoformat() if hasattr(x, "isoformat") else x) for x in r])
            if i % 500 == 0:
                yield buf.getvalue(); buf.seek(0); buf.truncate(0)
        yield buf.getvalue()
    name = f"audit-plateforme-{datetime.now().strftime('%Y%m%d-%H%M')}.csv"
    return StreamingResponse(stream(), media_type="text/csv; charset=utf-8",
                             headers={"Content-Disposition": f'attachment; filename="{name}"', "Cache-Control": "private, no-store"})


@router.get("/{event_id}")
def audit_event(event_id: UUID, actor_ctx: ActorContext = Depends(require_platform_actor), services: AppServices = Depends(get_services)):
    actor_ctx.require("platform.audit.read")
    try:
        with services.platform_db.platform_transaction() as c:
            return PlatformJournalQueries(PostgresPlatformJournal(c)).event(event_id)
    except NotFound as e:
        raise _http(e) from e
