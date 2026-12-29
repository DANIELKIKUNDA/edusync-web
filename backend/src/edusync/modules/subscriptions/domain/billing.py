"""The daily policy of a subscription, and what a confirmed payment changes. Pure rules."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from typing import Any, Mapping

from edusync.modules.subscriptions.domain.subscription import SubscriptionStatus
from edusync.shared.domain.errors import RuleViolation

AUTOMATIC_REASON = "Politique automatique d’échéance"
_LEFT_ALONE = frozenset({SubscriptionStatus.CANCELLED, SubscriptionStatus.EXPIRED, SubscriptionStatus.SUSPENDED})


def expected_status(*, current: SubscriptionStatus, period_end: date, grace_days: int, today: date) -> SubscriptionStatus:
    """The state a subscription must have on a given day; what a person decided is never overridden."""
    if current in _LEFT_ALONE or today <= period_end:
        return current
    if today <= period_end + timedelta(days=grace_days):
        return SubscriptionStatus.GRACE
    return SubscriptionStatus.LIMITED


def modules_status(status: SubscriptionStatus, *, blocking: bool) -> str:
    """The state of the modules that come with the subscription. Without `blocking` (owner's decision), a late payment closes nothing."""
    if not blocking:
        return "ACTIVE"
    return "ACTIVE" if status in {SubscriptionStatus.ACTIVE, SubscriptionStatus.GRACE} else "SUSPENDED"


def invoice_status(*, total: Decimal, paid_total: Decimal, due_on: date | None, today: date) -> str:
    if paid_total >= total:
        return "PAID"
    if paid_total > 0:
        return "PARTIALLY_PAID"
    if due_on is not None and due_on < today:
        return "OVERDUE"
    return "ISSUED"


@dataclass(frozen=True, slots=True)
class Settlement:
    paid_total: Decimal
    invoice_status: str

    @property
    def complete(self) -> bool:
        return self.invoice_status == "PAID"


def settle(payment: Mapping[str, Any], invoice: Mapping[str, Any]) -> Settlement:
    """A payment never pays more than what is left, nor in another currency."""
    total, already = Decimal(invoice["total"]), Decimal(invoice["paid_total"])
    amount = Decimal(payment["amount"])
    if payment["currency"] != invoice["currency"] or amount <= 0 or amount > total - already:
        raise ValueError("Montant ou devise incompatible avec la facture")
    paid = already + amount
    return Settlement(paid, "PAID" if paid == total else "PARTIALLY_PAID")


def invoice_total(subtotal: Decimal, *, discount: Decimal, fees: Decimal) -> Decimal:
    total = subtotal - discount + fees
    if total < 0:
        raise RuleViolation("La remise ne peut pas dépasser le montant facturé augmenté des frais")
    return total


def settle_by_hand(amount: Decimal, currency: str, invoice: Mapping[str, Any]) -> Settlement:
    """A payment typed by a person: same rule as `settle`, said so that the person can correct it."""
    left = Decimal(invoice["total"]) - Decimal(invoice["paid_total"])
    if currency != invoice["currency"]:
        raise RuleViolation("La devise du paiement doit être celle de la facture")
    if left <= 0:
        raise RuleViolation("Cette facture est déjà entièrement payée")
    if amount > left:
        raise RuleViolation(f"Le paiement dépasse le solde restant de {left} {invoice['currency']}")
    return settle({"amount": amount, "currency": currency}, invoice)


@dataclass(frozen=True, slots=True)
class PaidPeriod:
    start: date
    end: date
    modules_until: date | None


def modules_end(period_end: date, grace_days: int, *, blocking: bool) -> date | None:
    """The day the modules close by themselves; None = never."""
    return period_end + timedelta(days=int(grace_days)) if blocking else None


def paid_period(subscription: Mapping[str, Any], invoice: Mapping[str, Any], *, blocking: bool) -> PaidPeriod:
    """A paid invoice never shortens the period already paid; the modules stay open during the grace days."""
    end = max(subscription["current_period_end"], invoice["period_end"])
    return PaidPeriod(max(subscription["current_period_start"], invoice["period_start"]), end,
                      modules_end(end, subscription["grace_days"], blocking=blocking))
