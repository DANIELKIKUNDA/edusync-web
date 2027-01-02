"""What the automatic invoices and their reminders need from outside."""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from typing import Protocol
from uuid import UUID

from edusync.modules.subscriptions.domain.reminders import Claim
from edusync.modules.subscriptions.domain.renewal import Period, Renewal, Step


@dataclass(frozen=True, slots=True)
class Running:
    id: UUID
    school_id: UUID
    renewal: Renewal
    billed: Sequence[Period]


@dataclass(frozen=True, slots=True)
class Unpaid:
    id: UUID
    school_id: UUID
    phone: str | None
    claim: Claim
    told: frozenset[Step]


class RenewalBook(Protocol):
    def take_turn(self) -> bool:
        """One process at a time."""

    def running(self) -> Sequence[Running]:
        """Locked for the pass."""

    def issue(self, subscription_id: UUID, period: Period, due_on: date) -> None: ...

    def unpaid(self) -> Sequence[Unpaid]:
        """The invoices of the running subscriptions with something left to pay."""

    def note(self, invoice_id: UUID, step: Step, people: int) -> None:
        """Written with the message, so that the same reminder never goes twice."""


class Bell(Protocol):
    def school(self, unpaid: Unpaid, step: Step, title: str, body: str) -> int:
        """Those who read the subscription in this school; the number of people told."""

    def managers(self, unpaid: Unpaid, step: Step, title: str, body: str) -> None: ...
