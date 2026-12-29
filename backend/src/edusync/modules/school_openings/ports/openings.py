"""What the requests need from outside."""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Protocol
from uuid import UUID

from edusync.modules.school_openings.domain.opening import Opening, Wish


class OpeningBook(Protocol):
    """Writing side."""
    def next_number(self) -> int: ...
    def waiting_count(self) -> int: ...
    def same_waiting(self, wish: Wish) -> Opening | None:
        """The request this person already made for this school; holds the place until the end of the transaction."""

    def add(self, opening: Opening) -> None: ...
    def load(self, opening_id: UUID) -> Opening | None: ...
    def decide(self, opening: Opening, by: UUID) -> None: ...


class OpeningDirectory(Protocol):
    """Reading side."""
    def page(self, status: str, limit: int) -> list[Mapping[str, Any]]: ...
    def waiting(self) -> int: ...
    def told(self, person: UUID) -> bool:
        """Is this person among those told of each new request?"""


class Managers(Protocol):
    def tell(self, title: str, body: str, key: str) -> None: ...


class Applicant(Protocol):
    """The person who asked, reached by e-mail."""
    def tell(self, opening: Opening, title: str, body: str) -> bool:
        """False when no e-mail can leave: the person must be called."""


EXISTING = "EXISTING"


@dataclass(frozen=True, slots=True)
class Founded:
    school_id: UUID
    code: str
    name: str
    account: str                              # CREATED | EXISTING
    invitation_sent: bool
    temporary_password: str | None = None     # shown once, never stored


class SchoolFounder(Protocol):
    """The school, its modules and its first administrator, as the platform creates them everywhere else."""
    def found(self, wish: Wish) -> Founded: ...
