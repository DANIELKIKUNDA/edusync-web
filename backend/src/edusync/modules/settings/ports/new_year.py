"""What preparing a year reads and writes in one school. Every write leaves alone what the new year already has."""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from typing import Protocol
from uuid import UUID

from edusync.modules.settings.domain.new_year import YearSpan


@dataclass(frozen=True, slots=True)
class Price:
    id: UUID
    effective_from: date | None
    status: str


class YearReader(Protocol):
    def span(self, year_id: UUID) -> YearSpan | None: ...
    def counts(self, year_id: UUID) -> dict[str, int]:
        """How many of each kind a year would hand over (domain.new_year: CLASSES, PRICES …)."""


class YearCopier(YearReader, Protocol):
    def prices(self, year_id: UUID) -> list[Price]: ...
    def copy_classes(self, source: UUID, target: UUID) -> int: ...
    def copy_price(self, price: UUID, target: UUID, effective_from: date, status: str) -> bool:
        """False when the new year already has this price, or no longer has its class."""

    def copy_arrivals(self, source: UUID, target: UUID, by: UUID, in_force: bool) -> int:
        """The rules in force for the pupils who arrive during the year: in force again, or a draft to look at. Rules taken over."""

    def arrivals_missing(self, year_id: UUID) -> bool:
        """A monthly price of this year has no rule in force for the arrivals."""

    def copy_discounts(self, source: UUID, target: UUID) -> int: ...
    def copy_admission(self, source: UUID, target: UUID) -> int: ...
    def copy_programmes(self, source: UUID, target: UUID, by: UUID) -> int: ...
    def copy_criteria(self, source: UUID, target: UUID) -> int: ...


PublishPrices = Callable[[UUID], object]                 # the due dates of every class, from the prices in force
