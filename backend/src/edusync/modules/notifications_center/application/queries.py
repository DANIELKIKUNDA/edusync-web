"""Reads of the notification centre: the bell, the devices, the history of the announcements."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any
from uuid import UUID

from edusync.modules.notifications_center.domain import inbox
from edusync.modules.notifications_center.domain.campaigns import HistoryFilters, Reader
from edusync.modules.notifications_center.domain.inbox import After, InboxFilters
from edusync.modules.notifications_center.ports.notifications import Bell, CampaignHistory
from edusync.shared.application.errors import NotFound


@dataclass(slots=True)
class InboxQueries:
    bell: Bell

    def page(self, reader: Reader, filters: InboxFilters, after: After | None, limit: int) -> dict[str, Any]:
        limit = inbox.page_size(limit)
        return inbox.page(self.bell.page(reader, filters, after, limit + 1), limit, self.bell.unread(reader))


@dataclass(slots=True)
class CampaignQueries:
    history: CampaignHistory

    def page(self, filters: HistoryFilters, after: After | None, limit: int, offset: int) -> dict[str, Any]:
        limit = inbox.page_size(limit)
        rows = self.history.page(filters, after, limit + 1, max(0, offset))
        return {"items": rows[:limit], "total": self.history.count(filters), "has_more": len(rows) > limit, "limit": limit, "offset": offset}

    def one(self, campaign_id: UUID) -> dict[str, Any]:
        """The target is described by names, never by the full list of recipients."""
        row = self.history.one(campaign_id)
        if row is None:
            raise NotFound("Notification introuvable")
        asked = row["target_json"] or {}
        target: dict[str, Any] = {"type": row["target_scope"]}
        if ids := [str(x) for x in (asked.get("school_ids") or [])]:
            target |= {"schools": self.history.schools(ids), "schools_total": len(ids)}
        if role := asked.get("role_code"):
            target["role"] = self.history.role_label(role) or role
        if user := asked.get("user_id"):
            target["user"] = self.history.user_name(str(user))
        event = self.history.audit_event(campaign_id)
        return {**row, "target": target, "audit_event_id": str(event) if event else None}
