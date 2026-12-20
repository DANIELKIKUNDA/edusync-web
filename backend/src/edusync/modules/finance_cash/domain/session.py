"""A cashier's session: when it may open, who may look at it, and what money should be in the drawer."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Iterable, Mapping
from uuid import UUID

CURRENCIES = ("CDF", "USD")                 # never added together
ZERO = Decimal("0")


class SessionNotFound(LookupError):
    pass


class NotYourSession(PermissionError):
    pass


class SecondSessionToday(ValueError):
    """The cashier already closed today: the screen must ask before opening again (owner, 2026-11-27)."""


@dataclass(frozen=True, slots=True)
class Movements:
    """What went through one session, per currency."""
    receipts: Mapping[str, Decimal] = field(default_factory=dict)
    advance_funds: Mapping[str, Decimal] = field(default_factory=dict)
    expenses: Mapping[str, Decimal] = field(default_factory=dict)
    reversals: Mapping[str, Decimal] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class Closing:
    closed_at: datetime
    hour: str                               # « 13 h 26 », the school's time


def statement(session: Mapping[str, Any], moved: Movements) -> dict[str, Any]:
    """The session with, per currency, opening + receipts − expenses − reversals = expected cash, and the gap once counted."""
    shown = dict(session)
    for currency in CURRENCIES:
        key = currency.lower()
        opening = Decimal(str(session.get(f"opening_{key}") or 0))
        receipts = moved.receipts.get(currency, ZERO) + moved.advance_funds.get(currency, ZERO)
        expenses, reversals = moved.expenses.get(currency, ZERO), moved.reversals.get(currency, ZERO)
        expected, counted = opening + receipts - expenses - reversals, session.get(f"counted_{key}")
        shown[key] = {"opening": str(opening), "receipts": str(receipts), "expenses": str(expenses), "reversals": str(reversals),
                      "expected_cash": str(expected), "counted": None if counted is None else str(counted),
                      "variance": None if counted is None else str(Decimal(str(counted)) - expected)}
    return shown


def add_up(statements: Iterable[Mapping[str, Any]], fields: Iterable[str]) -> dict[str, dict[str, Decimal]]:
    rows, fields = list(statements), tuple(fields)
    return {c: {f: sum((Decimal(s[c.lower()][f] or 0) for s in rows), ZERO) for f in fields} for c in CURRENCIES}


def refuse_if_open(open_since: date | None, today: date) -> None:
    if open_since is None:
        return
    if open_since >= today:
        raise ValueError("Votre caisse est déjà ouverte")
    raise ValueError(f"Votre caisse est déjà ouverte : celle du {open_since:%d/%m/%Y}. Clôturez-la d'abord, puis ouvrez la caisse d'aujourd'hui.")


def refuse_if_closed_today(closing: Closing | None, *, confirmed: bool, offline: bool, made_at: datetime | None) -> None:
    """2026-11-27 (owner): a cashier closed at 13 h 26 and a second session opened at once, then stayed open all night."""
    if closing is None:
        return
    if offline:
        if made_at is not None and made_at < closing.closed_at:         # opened without network BEFORE the closure: already past
            raise ValueError(f"Ouverture hors connexion ignorée : cette caisse a déjà été clôturée après, à {closing.hour}.")
    elif not confirmed:
        raise SecondSessionToday(f"Vous avez déjà clôturé votre caisse aujourd'hui à {closing.hour}. Ouvrir une 2e caisse ?")


def require_visible(session: Mapping[str, Any] | None, membership_id: UUID, *, sees_all: bool) -> Mapping[str, Any]:
    if session is None:
        raise SessionNotFound("Caisse introuvable")
    if str(session["membership_id"]) != str(membership_id) and not sees_all:
        raise NotYourSession("Cette caisse appartient à un autre caissier")
    return session
