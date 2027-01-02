"""The money EduSync claims by itself: which period is billed and when, and when the school is reminded. Pure rules.

Owner, 2027-01-02: « un vrai système doit obligatoirement lui-même suivre l'argent ». Nothing here closes a module."""
from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from enum import StrEnum

from edusync.modules.subscriptions.domain.subscription import BillingCycle, SubscriptionStatus, period_end
from edusync.shared.domain.errors import RuleViolation

BILLED_BEFORE = timedelta(days=7)          # the invoice comes one week before the period it pays
NEVER_OLDER_THAN = timedelta(days=31)      # an older period is a debt that a person decides, never the machine
SILENT_AFTER = 45                          # days late: the school has been reminded enough, somebody calls
OFFICE_HOURS = range(8, 18)                # a phone never rings for money at night
_STOPPED = frozenset({SubscriptionStatus.CANCELLED, SubscriptionStatus.EXPIRED, SubscriptionStatus.SUSPENDED})


@dataclass(frozen=True, slots=True)
class Period:
    """`end` is the first day of the next period."""
    start: date
    end: date

    def overlaps(self, other: "Period") -> bool:
        return self.start < other.end and other.start < self.end

    @property
    def last_day(self) -> date:
        return self.end - timedelta(days=1)


@dataclass(frozen=True, slots=True)
class Renewal:
    """What the rules need to know of a subscription."""
    status: SubscriptionStatus
    cycle: BillingCycle
    current: Period
    automatic: bool
    price: Decimal


def periods_to_bill(subscription: Renewal, billed: Iterable[Period], today: date) -> list[Period]:
    """Every period that has begun or begins within a week and has no invoice yet."""
    if not subscription.automatic or subscription.status in _STOPPED or subscription.price <= 0:
        return []
    done, out = list(billed), []
    start = subscription.current.start if subscription.status is SubscriptionStatus.PENDING_PAYMENT else subscription.current.end
    while start <= today + BILLED_BEFORE:
        period = Period(start, period_end(start, subscription.cycle))
        if period.start >= today - NEVER_OLDER_THAN and not any(period.overlaps(p) for p in done):
            out.append(period)
        start = period.end
    return out


def due_day(period: Period, today: date) -> date:
    """The first day of the period; a week at least to pay."""
    return max(period.start, today + BILLED_BEFORE)


def refuse_twice(period: Period, billed: Iterable[Period]) -> None:
    """The same month is never claimed twice, by hand either."""
    if any(period.overlaps(p) for p in billed):
        raise RuleViolation("Cette période a déjà une facture. Ouvrez l’onglet « Factures » pour la retrouver.")


class Step(StrEnum):
    ISSUED = "ISSUED"
    SOON = "SOON"
    DUE = "DUE"
    LATE_3 = "LATE_3"
    LATE_7 = "LATE_7"
    LATE_15 = "LATE_15"
    LATE_30 = "LATE_30"

    @property
    def late(self) -> bool:
        return self.value.startswith("LATE")


_REACHED = ((30, Step.LATE_30), (15, Step.LATE_15), (7, Step.LATE_7), (3, Step.LATE_3), (0, Step.DUE), (-3, Step.SOON))


def step_reached(due_on: date, today: date) -> Step | None:
    """The last reminder whose day has come: the earlier ones, if missed, are never sent afterwards."""
    days = (today - due_on).days
    if days > SILENT_AFTER:
        return None
    return next((step for since, step in _REACHED if days >= since), Step.ISSUED)
