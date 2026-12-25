"""The fees of a pupil who changes class during the year (owner, 2026-12-24 and 25). Pure rules.

The year is never recomputed: the months before the change keep the price of the old class; from the month of the change, he
pays the price of the new one, whatever the day. A fee without a date, or due before that month, stays as it is.
What was already paid stays paid: dearer, the family owes the difference; cheaper, the difference is an advance of the family.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Iterable

REPRICE, STOP, ADD, KEEP = "REPRICE", "STOP", "ADD", "KEEP"


@dataclass(frozen=True, slots=True)
class Owed:
    """A fee the pupil already has."""
    charge_id: str
    fee: str
    period: str | None                       # '09', 'T1', '*'; None when it follows no schedule
    due: date | None
    settled: Decimal
    currency: str
    active: bool = True


@dataclass(frozen=True, slots=True)
class Price:
    """The same fee in the new class."""
    schedule_id: str
    fee: str
    period: str
    due: date
    currency: str


@dataclass(frozen=True, slots=True)
class Step:
    action: str
    charge_id: str | None = None
    schedule_id: str | None = None


def first_month(change: date) -> date:
    return change.replace(day=1)


@dataclass(frozen=True, slots=True)
class Moves:
    """The classes of a pupil during the year: the first one, then each change (date, new class), oldest first."""
    first: str
    changes: tuple[tuple[date, str], ...] = ()

    @property
    def classes(self) -> list[str]:
        return sorted({self.first, *(c for _, c in self.changes)})

    def class_for(self, due: date | None) -> str:
        """Whose price a fee follows: the month of a change already belongs to the new class."""
        found = self.first
        for on, to in self.changes:
            if due is not None and first_month(on) <= due:
                found = to
        return found


def plan(change: date, owed: Iterable[Owed], prices: Iterable[Price]) -> list[Step]:
    since = first_month(change)
    left = {(p.fee, p.period): p for p in prices if p.due >= since}
    steps: list[Step] = []
    for o in owed:
        if o.period is None or o.due is None or o.due < since:
            if o.active:
                left.pop((o.fee, o.period), None)                   # already owed at the old price: never twice
            continue
        price = left.pop((o.fee, o.period), None)
        if price is not None and (o.settled == 0 or price.currency == o.currency):
            steps.append(Step(REPRICE, o.charge_id, price.schedule_id))
        elif o.active and price is None and o.settled == 0:
            steps.append(Step(STOP, o.charge_id))                   # the new class does not have this fee
        elif o.active:
            steps.append(Step(KEEP, o.charge_id))                   # money received, in another currency or for a fee of the old class
    return steps + [Step(ADD, None, p.schedule_id) for p in left.values()]


def terms(new_net: Decimal, paid: Decimal) -> tuple[Decimal, Decimal]:
    """(net of the fee, what is taken off it): a fee never goes below what was paid; the rest becomes an advance."""
    net = max(new_net, paid)
    return net, net - new_net
