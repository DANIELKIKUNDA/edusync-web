"""Starting a free trial, and reading where it stands."""
from __future__ import annotations

from collections.abc import Collection
from dataclasses import dataclass
from datetime import date
from typing import Any
from uuid import UUID

from edusync.modules.school_modules.domain.catalog import formula, monthly_price
from edusync.modules.subscriptions.domain.trial import Trial
from edusync.modules.subscriptions.ports.trial import TrialBook, TrialReads


@dataclass(slots=True)
class BeginTrialHandler:
    book: TrialBook

    def begin(self, school_id: UUID, today: date) -> None:
        self.book.begin(school_id, Trial.begin(today))


@dataclass(slots=True)
class TrialQueries:
    reads: TrialReads

    def of(self, school_id: UUID, today: date) -> dict[str, Any] | None:
        trial = self.reads.of(school_id)
        return self._shown(trial, self.reads.modules(school_id), today) if trial else None

    def all(self, today: date) -> list[dict[str, Any]]:
        """Those that end first come first; those already over are at the top."""
        rows = [{"school_id": str(r["school_id"]), "school_name": r["name"], "phone": r["phone"], **self._shown(r["trial"], r["modules"], today)}
                for r in self.reads.all()]
        return sorted(rows, key=lambda r: (r["last_day"], r["school_name"]))

    @staticmethod
    def _shown(trial: Trial, modules: Collection[str], today: date) -> dict[str, Any]:
        price = monthly_price(modules)
        return {"starts_on": trial.starts_on.isoformat(), "last_day": trial.last_day.isoformat(), "days_left": trial.days_left(today),
                "formula": formula(modules), "monthly_price": None if price is None else format(price, "f"), "currency": "USD"}
