"""Writing side: what a command loads and saves."""
from __future__ import annotations

from collections.abc import Collection, Mapping
from dataclasses import dataclass
from typing import Any, Protocol
from uuid import UUID

from edusync.modules.organisations.domain.organisation import Organisation
from edusync.modules.organisations.domain.policy import Policy


@dataclass(frozen=True, slots=True)
class Person:
    id: UUID
    email: str
    full_name: str
    active: bool
    temporary_password: str | None = None                # only for an account that has just been opened, shown once


class OrganisationRegistry(Protocol):
    def next_number(self) -> int: ...
    def add(self, organisation: Organisation, policy: Policy, by: UUID) -> None: ...

    def load(self, organisation_id: UUID) -> tuple[Organisation, Policy] | None:
        """Locked until the end of the transaction: two changes never mix."""

    def save(self, organisation: Organisation) -> None: ...
    def save_policy(self, organisation_id: UUID, policy: Policy, by: UUID) -> None: ...


class Attachments(Protocol):
    def school(self, school_id: UUID) -> Mapping[str, Any] | None:
        """id, name, status; locked."""

    def organisation_of(self, school_id: UUID) -> UUID | None: ...
    def schools_of(self, organisation_id: UUID) -> list[UUID]: ...
    def attach(self, organisation_id: UUID, school_id: UUID, by: UUID) -> None: ...
    def detach(self, organisation_id: UUID, school_id: UUID, by: UUID, reason: str) -> bool: ...


class Members(Protocol):
    def role_of(self, organisation_id: UUID, user_id: UUID) -> str | None: ...
    def add(self, organisation_id: UUID, user_id: UUID, role: str, by: UUID) -> None: ...
    def change_role(self, organisation_id: UUID, user_id: UUID, role: str) -> None: ...

    def withdraw(self, organisation_id: UUID, user_id: UUID, by: UUID) -> bool:
        """False when the person is not a member. Closes the sessions opened on this organisation."""


class Accounts(Protocol):
    def find(self, email: str) -> Person | None: ...

    def open(self, email: str, full_name: str) -> Person:
        """A new account whose temporary password must be replaced at the first sign-in."""


class SchoolDirection(Protocol):
    def tell(self, school_id: UUID, roles: Collection[str], title: str, body: str) -> int:
        """How many people were told."""


class SchoolModules(Protocol):
    def active_codes(self, school_id: UUID) -> set[str]: ...
