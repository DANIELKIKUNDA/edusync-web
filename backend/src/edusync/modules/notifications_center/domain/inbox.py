"""The bell of one account in one space, and the devices that ring."""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from uuid import UUID

from edusync.modules.notifications_center.domain.campaigns import SEVERITIES
from edusync.shared.domain.errors import RuleViolation


@dataclass(frozen=True, slots=True)
class InboxFilters:
    status: str | None = None
    severity: str | None = None

    @classmethod
    def of(cls, status: str | None, severity: str | None) -> InboxFilters:
        if status not in (None, "", "all", "unread", "read"):
            raise RuleViolation("Filtre de statut invalide", 422)
        if severity not in (None, "", *SEVERITIES):
            raise RuleViolation("Filtre de gravité invalide", 422)
        return cls(None if status in (None, "", "all") else status, severity or None)


@dataclass(frozen=True, slots=True)
class After:
    """Where the previous page stopped."""
    at: datetime
    id: UUID

    @classmethod
    def of(cls, at: str | None, id: UUID | None) -> After | None:
        if (at is None) != (id is None):
            raise RuleViolation("Curseur incomplet", 422)
        if not at:
            return None
        try:
            return cls(datetime.fromisoformat(at), id)
        except ValueError as exc:
            raise RuleViolation("Curseur invalide", 422) from exc


def page_size(limit: int) -> int:
    return max(1, min(limit, 100))


def page(rows: Sequence[dict[str, Any]], limit: int, unread: int) -> dict[str, Any]:
    """rows: one more than the page, to know whether there is a next one."""
    items = list(rows[:limit])
    last = items[-1] if len(rows) > limit and items else None
    return {"items": items, "unread": unread, "next_cursor": {"at": last["created_at"].isoformat(), "id": str(last["id"])} if last else None}


@dataclass(frozen=True, slots=True)
class PushChannel:
    """What this server can send: the simulated provider never exists in a protected environment."""
    configured: str
    protected: bool

    def check(self, provider: str) -> None:
        simulated = self.configured in {"fake", "mock"} and not self.protected
        if not ((provider == "FCM" and (self.configured == "fcm" or simulated)) or (provider == "MOCK" and not self.protected)):
            raise RuleViolation("Ce fournisseur de notifications push n’est pas configuré sur ce serveur", 409)


@dataclass(frozen=True, slots=True)
class Device:
    provider: str
    token: str                     # never logged, encrypted at rest
    label: str | None = None
    device_id: UUID | None = None
    platform: str | None = None
    browser: str | None = None
