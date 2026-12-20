"""What the direction may grant a family: a fee paid later (report) or a fixed amount at each visit (plan de paiement).

Nothing is ever erased: a report or a plan is ended, with a reason."""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any, Iterable, Mapping
from uuid import UUID

PERIODIC = ("MONTHLY", "PERIODIC", "INSTALLMENT")


class NotFound(LookupError):
    pass


class OutOfScope(PermissionError):
    pass


@dataclass(frozen=True, slots=True)
class CurrentEnrollment:
    """The validated enrollment of the active school year."""
    id: UUID
    student_id: UUID
    year_start: date | None
    year_end: date | None


def clear_reason(reason: str) -> str:
    reason = " ".join((reason or "").split())
    if len(reason) < 3:
        raise ValueError("Le motif est obligatoire : écrivez pourquoi")
    return reason


def check_deferral_date(until: date, today: date, year_end: date | None) -> None:
    if until < today:
        raise ValueError("La date limite du report doit être aujourd’hui ou plus tard")
    if year_end and until > year_end:
        raise ValueError(f"La date limite ne peut pas dépasser la fin de l'année scolaire ({year_end:%d/%m/%Y})")


def fee_to_defer(due: Mapping[str, Any], charge_id: UUID) -> Mapping[str, Any]:
    """Only a fee asked at the enrollment may be deferred, and only while something is owed on it."""
    item = next((i for i in [*due["items"], *due.get("deferred", [])] if i["charge_id"] == str(charge_id)), None)
    if item is None:
        raise ValueError("Seul un frais exigé à l'inscription (par exemple juin) peut être reporté")
    if Decimal(item["balance"]) <= 0:
        raise ValueError("Ce frais est déjà payé : rien à reporter")
    return item


def still_owed(items: Iterable[Mapping[str, Any]]) -> list[Mapping[str, Any]]:
    return [i for i in items if Decimal(i["balance"]) > 0]


@dataclass(frozen=True, slots=True)
class PaymentPlan:
    amount: Decimal
    currency: str
    start: date | None                      # first days of month
    until: date | None

    @classmethod
    def of(cls, amount: Decimal, currency: str, start_month: str | None, until_month: str | None, *, today: date, enrollment: CurrentEnrollment) -> PaymentPlan:
        start, until = month_start(start_month), month_start(until_month)
        if until and enrollment.year_end and until > enrollment.year_end:
            raise ValueError("Le mois de fin ne peut pas dépasser la fin de l'année scolaire")
        if until and until < today.replace(day=1):
            raise ValueError("Le mois de fin est déjà passé")
        if start and start > today:
            raise ValueError("Le plan ne peut pas commencer dans le futur")
        if start and enrollment.year_start and start < enrollment.year_start.replace(day=1):
            raise ValueError("Le plan ne peut pas commencer avant l'année scolaire")
        if start and until and until < start:
            raise ValueError("Le mois de fin est avant le mois de départ")
        return cls(amount, currency, start, until)


def month_start(month: str | None) -> date | None:
    return date.fromisoformat(month + "-01") if month else None


def owed_by_plan(charges: Iterable[Mapping[str, Any]]) -> dict[str, str]:
    """What a plan must cover: the periodic fees still owed (months, tranches), per currency."""
    owed: dict[str, Decimal] = {}
    for charge in charges:
        if charge["periodicity"] in PERIODIC:
            owed[charge["currency"]] = owed.get(charge["currency"], Decimal(0)) + Decimal(charge["remaining"])
    return {currency: str(amount) for currency, amount in owed.items()}


def detect(passage_list: list[dict[str, Any]], monthly: dict[str, Decimal]) -> dict[str, Any] | None:
    """A family rhythm: at least two passages of the same amount that is not the normal monthly amount (nor a multiple of
    it — paying two months at once is not a plan). The most frequent amount wins, then the most recent."""
    seen: dict[tuple[str, Decimal], list[str]] = defaultdict(list)
    for p in passage_list:
        amount, cur = Decimal(p["amount"]), p["currency"]
        fee = monthly.get(cur)
        if amount <= 0 or (fee and fee > 0 and amount % fee == 0):
            continue
        seen[(cur, amount)].append(p["date"])
    best = [(len(d), max(d), k, d) for k, d in seen.items() if len(d) >= 2]
    if not best:
        return None
    _, _, (cur, amount), dates = max(best)
    dates = sorted(dates)
    return {"amount": str(amount), "currency": cur, "start_month": dates[0][:7], "dates": dates}
