"""The free trial of a new school (owner, 2026-12-28: « 30 jours d'essai gratuit »). Pure rules.

It only counts the days: its end closes nothing. A school without a trial (those opened before, those under a direct contract) has none to show."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

FREE_DAYS = 30


@dataclass(frozen=True, slots=True)
class Trial:
    starts_on: date
    ends_on: date                             # the first day that is no longer free

    @classmethod
    def begin(cls, today: date) -> Trial:
        return cls(today, today + timedelta(days=FREE_DAYS))

    @property
    def last_day(self) -> date:
        return self.ends_on - timedelta(days=1)

    def days_left(self, today: date) -> int:
        """Today included: 30 on the first day, 1 on the last one, then 0."""
        return min(FREE_DAYS, max(0, (self.ends_on - today).days))
