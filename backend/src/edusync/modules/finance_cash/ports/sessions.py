"""Cash sessions: reading (SessionReader) and opening or closing (SessionLedger) are two separate ports."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any, Collection, Mapping, Protocol, Sequence
from uuid import UUID

from edusync.modules.finance_cash.domain.session import Closing, Movements


@dataclass(frozen=True, slots=True)
class SessionFilter:
    start: date
    end: date
    status: str | None = None
    membership_id: UUID | None = None       # None: every cashier


class SessionReader(Protocol):
    def current(self, membership_id: UUID) -> dict[str, Any] | None: ...

    def of_day(self, day: date | None, membership_id: UUID | None = None) -> list[dict[str, Any]]:
        """Oldest first; no day means today."""

    def find(self, session_id: UUID) -> dict[str, Any] | None: ...

    def page(self, wanted: SessionFilter, limit: int, offset: int) -> tuple[int, list[dict[str, Any]]]: ...

    def movements(self, session_ids: Sequence[UUID]) -> Mapping[UUID, Movements]:
        """The figures of all these sessions, read together."""

    def operations(self, session_id: UUID) -> list[dict[str, Any]]: ...

    def by_fee(self, session_id: UUID) -> list[dict[str, Any]]: ...

    def openers(self, session_ids: Sequence[UUID]) -> Mapping[UUID, UUID]: ...

    def reversals_by_direction(self, day: date | None) -> Mapping[str, Decimal]:
        """Money given back that day outside every cashier's session."""


class UserNames(Protocol):
    def find(self, user_ids: Collection[UUID]) -> Mapping[str, str]: ...


class SessionLedger(Protocol):
    def today(self) -> date: ...

    def open_for_update(self) -> dict[str, Any] | None: ...

    def last_closing_today(self) -> Closing | None: ...

    def require_school_day_open(self, day: date) -> None: ...

    def open(self, opening: Mapping[str, Decimal]) -> dict[str, Any] | None:
        """None when another request of the same cashier opened one at the same moment."""

    def close(self, session_id: UUID, counted: Mapping[str, Decimal], note: str | None) -> dict[str, Any]: ...


class ClosingNotice(Protocol):
    def send(self, statement: Mapping[str, Any]) -> None:
        """Tells the finance supervision; never blocks the closure."""
