"""« Préparer la nouvelle année »: one gesture takes over the settings of the year before. Run twice, it only completes."""
from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from edusync.modules.settings.domain import new_year as ny
from edusync.modules.settings.ports.new_year import PublishPrices, YearCopier, YearReader


@dataclass(slots=True)
class NewYearQueries:
    reader: YearReader

    def to_carry_over(self, source: UUID) -> dict:
        if self.reader.span(source) is None:
            raise LookupError("Année scolaire introuvable")
        return self.reader.counts(source)


@dataclass(frozen=True, slots=True)
class PrepareYear:
    source: UUID
    target: UUID
    by: UUID
    prices: str = ny.TO_CONFIRM
    arrivals: str = ny.TO_CONFIRM


@dataclass(slots=True)
class PrepareYearHandler:
    years: YearCopier
    publish: PublishPrices

    def handle(self, c: PrepareYear) -> dict:
        source, target = ny.check_years(self.years.span(c.source), self.years.span(c.target))
        carried = {ny.CLASSES: self.years.copy_classes(c.source, c.target)}          # first: the rest is attached to them
        carried[ny.PRICES] = sum(self.years.copy_price(p.id, c.target, ny.moved(p.effective_from, source, target), ny.price_status(p.status, c.prices))
                                 for p in self.years.prices(c.source))
        carried[ny.ARRIVALS] = self.years.copy_arrivals(c.source, c.target, c.by, ny.kept_in_force(c.arrivals))
        carried[ny.DISCOUNTS] = self.years.copy_discounts(c.source, c.target)
        carried[ny.ADMISSION] = self.years.copy_admission(c.source, c.target)
        carried[ny.PROGRAMMES] = self.years.copy_programmes(c.source, c.target, c.by)
        carried[ny.CRITERIA] = self.years.copy_criteria(c.source, c.target)
        if c.prices == ny.SAME and carried[ny.PRICES]:
            self.publish(c.target)
        return {"carried": carried, "left": ny.left_to_do(self.years.counts(c.target), c.prices, self.years.arrivals_missing(c.target))}
