"""Read side of the synchronisation screens."""
from __future__ import annotations

from datetime import datetime
from uuid import UUID

from edusync.modules.sync.domain.contracts import FINANCE_OFFLINE_POLICY
from edusync.modules.sync.domain.device_reports import device_state
from edusync.modules.sync.ports.desk import CapabilityHolders, MemberNames, SyncDesk
from edusync.shared.application.errors import Refused


OFFLINE_CASH = "finance.checkout.offline_cash"


def status(desk: SyncDesk, *, school_id: UUID, now: datetime, holders: CapabilityHolders | None = None) -> dict:
    """`pending_outbox` stays the server's own events waiting for the worker (unchanged contract); what the DEVICES keep
    comes from their snapshots (`devices_*`). `as_of` lets a copy read offline say how old it is."""
    pending = desk.count_outbox_events({"sid": str(school_id)})
    devices = desk.count_devices({"sid": str(school_id)})
    totals = desk.device_totals({"sid": school_id})
    out = {"pending_outbox": int(pending), "active_devices": int(devices),
           "devices_pending": int(totals.pending), "devices_oldest_pending_at": totals.oldest, "devices_refused": int(totals.refused),
           "as_of": now,
           "finance_offline_protocol": FINANCE_OFFLINE_POLICY["current_implemented_protocol"],
           "finance_offline_enabled_by_default": FINANCE_OFFLINE_POLICY["default_enabled"]}
    if holders is not None:                       # who may really collect cash without network in THIS school
        out["offline_cash_holders"] = int(holders.holders_of(school_id, OFFLINE_CASH))
    return out


def _named(items: list[dict], names: MemberNames | None, school_id: UUID) -> list[dict]:
    known = names.names(school_id, [i["user_id"] for i in items]) if names is not None and items else {}
    return [{**i, "member": known.get(str(i["user_id"]))} for i in items]


def installations(desk: SyncDesk, *, school_id: UUID, now: datetime, names: MemberNames | None = None, limit: int = 200) -> list[dict]:
    """Every copy of the app that reported, with what it keeps and its state (REFUSED, SILENT, WAITING, SYNCED)."""
    items = []
    for row in desk.device_reports({"sid": school_id, "lim": limit}):
        item = dict(row._mapping)
        item["state"] = device_state(pending=item["pending"], open_refusals=item["open_refusals"], reported_at=item["reported_at"], now=now)
        items.append(item)
    return _named(items, names, school_id)


def refusals(desk: SyncDesk, *, school_id: UUID, names: MemberNames | None = None, limit: int = 200) -> list[dict]:
    """Operations refused by the server on replay and still waiting on a device for a decision."""
    return _named([dict(r._mapping) for r in desk.open_refusals({"sid": school_id, "lim": limit})], names, school_id)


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
