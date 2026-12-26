"""The register of the modules each school has. A withdrawal never deletes: the history stays complete."""
from __future__ import annotations

from collections.abc import Sequence
from typing import Any, Mapping, Protocol
from uuid import UUID

Row = Mapping[str, Any]


class FinanceSwitch(Protocol):
    """What the school's own connection may ask."""

    def finance_active(self, school_id: UUID) -> bool: ...

    def enroller_grants(self, school_id: UUID, user_id: UUID, *, role: str, rights: Sequence[str], active_role: str | None = None) -> list[tuple]:
        """The enrollment rights of a member holding `role`, with the scopes of that role."""


class ModuleRegister(Protocol):
    def school(self, school_id: UUID) -> Row | None: ...
    def catalogue(self) -> dict[str, dict[str, Any]]: ...
    def active_codes(self, school_id: UUID) -> set[str]: ...
    def has(self, school_id: UUID, code: str) -> bool: ...

    def latest(self, school_id: UUID) -> list[Row]:
        """One line per module the school has or had: the active one, else the last."""

    def give(self, school_id: UUID, code: str, reason: str) -> int:
        """1 when it was missing, 0 when the school already has it."""

    def open(self, school_id: UUID, code: str, reason: str) -> UUID: ...

    def close(self, school_id: UUID, code: str, reason: str) -> Row | None: ...

    def record_not_taken(self, school_id: UUID, code: str, reason: str) -> None: ...
