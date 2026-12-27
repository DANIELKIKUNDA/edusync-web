"""Reading side: what the screens ask. Nothing here changes anything."""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Protocol
from uuid import UUID

from edusync.modules.organisations.domain.figures import SchoolFigures
from edusync.modules.organisations.domain.policy import Policy

Row = Mapping[str, Any]


class OrganisationDirectory(Protocol):
    """The platform's register."""
    def search(self, q: str | None, kind: str | None, status: str | None) -> list[Row]: ...
    def sheet(self, organisation_id: UUID) -> Row | None: ...
    def policy(self, organisation_id: UUID) -> Policy: ...
    def schools(self, organisation_id: UUID) -> list[Row]: ...
    def members(self, organisation_id: UUID) -> list[Row]: ...
    def history(self, organisation_id: UUID) -> list[Row]: ...
    def free_schools(self, q: str | None, limit: int) -> list[Row]: ...


class Access(Protocol):
    """Which organisations this person may open now."""
    def of_person(self, user_id: UUID) -> list[Row]: ...
    def member(self, organisation_id: UUID, user_id: UUID) -> Row | None:
        """name, code, role, when the person, the membership and the organisation are all active."""

    def policy(self, organisation_id: UUID) -> Policy: ...


class Portfolio(Protocol):
    """The schools of ONE organisation, with their modules."""
    def schools(self, organisation_id: UUID, q: str | None = None) -> list[Row]: ...
    def school(self, organisation_id: UUID, school_id: UUID) -> Row | None:
        """None for a school of another organisation, exactly like a school that does not exist."""


class OwnOrganisation(Protocol):
    """What a school may read about its own organisation, on its own connection."""
    def of_school(self, school_id: UUID) -> tuple[Row, Policy] | None: ...


class SchoolCounts(Protocol):
    """The pupils of several schools, class by class, each in its own active year."""
    def of(self, schools: list[Row]) -> list[SchoolFigures]:
        """One answer per school, in the same order. A school that cannot be read is said so: it never stops the others."""
