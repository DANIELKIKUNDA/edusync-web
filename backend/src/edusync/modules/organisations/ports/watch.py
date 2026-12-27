"""What the daily watch of an organisation reads and writes down, and what its people read of it."""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime
from typing import Protocol
from uuid import UUID

from edusync.modules.organisations.domain.followup import Signal
from edusync.modules.organisations.domain.members import OrganisationActor
from edusync.modules.organisations.domain.policy import Policy
from edusync.modules.organisations.domain.signals import Before, Observed, SchoolLife
from edusync.modules.organisations.ports.reading import Row


class SchoolLives(Protocol):
    def of(self, schools: list[Row], today: date) -> list[SchoolLife | None]:
        """One answer per school, in the same order; None for one that cannot be read."""


class WatchBook(Protocol):
    """Of ONE organisation, in one transaction: a watch that fails leaves nothing behind and is done again."""
    def take_day(self, today: date) -> bool:
        """False when this day is already done or in other hands."""

    def policy(self) -> Policy: ...
    def before(self, today: date) -> dict[UUID, Before]:
        """Each school as it was about a month ago."""

    def measure(self, schools: Sequence[Observed], today: date) -> None: ...
    def open_signals(self) -> list[Signal]: ...
    def keep(self, signals: Sequence[Signal]) -> None: ...
    def people(self) -> list[OrganisationActor]: ...
    def ring(self, user_id: UUID, words: str) -> None: ...


@dataclass(frozen=True, slots=True)
class Told:
    """What the screen starts from."""
    checked_at: datetime | None      # both in the time of the school
    seen_at: datetime | None         # when this person last opened the page


class SignalReader(Protocol):
    def told(self, organisation_id: UUID, user_id: UUID) -> Told: ...
    def recent(self, organisation_id: UUID, settled_since: date) -> list[tuple[Signal, str]]:
        """(the signal, the name of its school), for the schools attached today."""


class SeenBook(Protocol):
    def opened(self, organisation_id: UUID, user_id: UUID) -> None: ...


