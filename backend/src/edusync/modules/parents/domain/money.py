"""What the family owes, said the way a parent asks: what is late, what is this month, what comes later. Pure."""
from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

ZERO = Decimal("0")


@dataclass(frozen=True, slots=True)
class Charge:
    label: str
    currency: str
    expected: Decimal
    settled: Decimal
    due_date: date | None

    @property
    def left(self) -> Decimal:
        return max(self.expected - self.settled, ZERO)

    def moment(self, today: date) -> str:
        """RDC rule (owner, 2026-12-01): a school month is paid after it is consumed; it is late once its calendar month is over."""
        if self.left == ZERO:
            return "PAID"
        if self.due_date is None:
            return "NOW"
        due, now = (self.due_date.year, self.due_date.month), (today.year, today.month)
        return "LATE" if due < now else "NOW" if due == now else "LATER"


def by_currency(amounts: Iterable[tuple[str, Decimal]]) -> list[dict]:
    total: dict[str, Decimal] = defaultdict(lambda: ZERO)
    for currency, amount in amounts:
        total[currency] += amount
    return [{"currency": c, "amount": str(a)} for c, a in sorted(total.items()) if a]


def receipt_of(payments: list[dict], payment_id: str) -> dict:
    """A receipt opens only for a payment of this very child, and never once the school cancelled it."""
    found = next((p for p in payments if p["id"] == payment_id), None)
    if found is None:
        raise LookupError("Reçu introuvable.")
    if found["cancelled"]:
        raise LookupError("Ce reçu a été annulé par l’école. Demandez pourquoi à la caisse.")
    return found


def situation(charges: list[Charge], today: date) -> dict:
    fees = [{"label": c.label, "currency": c.currency, "expected": str(c.expected), "settled": str(c.settled), "left": str(c.left),
             "due_date": c.due_date, "state": c.moment(today), "partial": ZERO < c.settled < c.expected} for c in charges if c.expected > ZERO]
    late = [c for c in charges if c.moment(today) == "LATE"]
    return {"late": by_currency((c.currency, c.left) for c in late), "late_labels": [c.label for c in late],
            "now": by_currency((c.currency, c.left) for c in charges if c.moment(today) == "NOW"), "paid": by_currency((c.currency, c.settled) for c in charges), "fees": fees}


def late_labels(charges: list[Charge], today: date) -> list[str]:
    """Empty = in order with the past months."""
    return [c.label for c in charges if c.moment(today) == "LATE"]
