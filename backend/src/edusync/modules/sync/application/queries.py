"""Read side of the synchronisation screens."""
from __future__ import annotations

from datetime import datetime
from uuid import UUID

from edusync.modules.sync.domain.contracts import FINANCE_OFFLINE_POLICY
from edusync.modules.sync.ports.desk import SyncDesk
from edusync.shared.application.errors import Refused


def status(desk: SyncDesk, *, school_id: UUID) -> dict:
    pending = desk.count_outbox_events({"sid": str(school_id)})
    devices = desk.count_devices({"sid": str(school_id)})
    return {"pending_outbox": int(pending), "active_devices": int(devices),
            "finance_offline_protocol": FINANCE_OFFLINE_POLICY["current_implemented_protocol"],
            "finance_offline_enabled_by_default": FINANCE_OFFLINE_POLICY["default_enabled"]}


def devices(desk: SyncDesk, *, school_id: UUID) -> list[dict]:
    return [dict(r._mapping) for r in desk.select_devices({"sid": school_id})]


def _page(read, *, school_id: UUID, limit: int, cursor_at: datetime | None, cursor_id: UUID | None, at: str) -> dict:
    """Keyset page (newest first): the cursor is (`at`, id) of the last row shown."""
    if (cursor_at is None) != (cursor_id is None):
        raise Refused("Le curseur doit être complet", 422)
    params = {"sid": school_id, "lim": limit + 1}
    if cursor_at is not None:
        params.update(ca=cursor_at, cid=cursor_id)
    rows = read(params, after=cursor_at is not None)
    more = len(rows) > limit
    items = [dict(r._mapping) for r in rows[:limit]]
    last = items[-1] if more and items else None
    return {"items": items, "limit": limit, "has_more": more, "next_cursor": ({at: last[at], "id": last["id"]} if last else None)}


def conflicts(desk: SyncDesk, *, school_id: UUID, limit: int, cursor_at: datetime | None, cursor_id: UUID | None) -> dict:
    return _page(desk.conflicts, school_id=school_id, limit=limit, cursor_at=cursor_at, cursor_id=cursor_id, at="received_at")


def pending_outbox(desk: SyncDesk, *, school_id: UUID, limit: int, cursor_at: datetime | None, cursor_id: UUID | None) -> dict:
    return _page(desk.pending_outbox, school_id=school_id, limit=limit, cursor_at=cursor_at, cursor_id=cursor_id, at="created_at")


def review_conflicts(desk: SyncDesk, *, school_id: UUID, limit: int) -> list[dict]:
    return [dict(r._mapping) for r in desk.select_sync_conflicts({"sid": school_id, "lim": limit})]
