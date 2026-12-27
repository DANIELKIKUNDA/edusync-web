"""The money of the schools, for the private promoter only (owner, 2026-12-26: « il suit tout : l'argent… »).

Two things are never mixed: Congolese francs and dollars. And two questions are kept apart: what is already to be paid today,
which alone says whether a school collects well, and the whole year, which is not due yet."""
from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from uuid import UUID

from edusync.modules.organisations.domain.figures import READ, WHY_MISSING, Heading
from edusync.modules.organisations.domain.members import OrganisationActor
from edusync.modules.organisations.domain.policy import MONEY

NO_FEES, NO_FINANCE = "NO_FEES", "NO_FINANCE"
WHY_NO_MONEY = {**WHY_MISSING, NO_FEES: "Aucun frais fixé cette année", NO_FINANCE: "Cette école n’utilise pas la partie Finance"}
CURRENCIES = ("CDF", "USD")
ZERO = Decimal("0")


def is_due(*, monthly: bool, due_date: date | None, today: date) -> bool:
    """A school month is paid after it is consumed: due once its calendar month is over. Any other fee: from its date."""
    if due_date is None:
        return not monthly
    return (due_date.year, due_date.month) < (today.year, today.month) if monthly else due_date <= today


@dataclass(frozen=True, slots=True)
class Fees:
    """What a class was asked and what it paid, in one currency. `settled` counts what was paid outside the cash desk too."""
    currency: str
    expected: Decimal = ZERO
    settled: Decimal = ZERO
    due: Decimal = ZERO
    due_settled: Decimal = ZERO

    @classmethod
    def of(cls, currency: str, expected: Decimal, settled: Decimal, covered: Decimal, *, due: bool) -> "Fees":
        """`covered`: the paid part, never above the fee, so that one pupil's excess does not hide another's delay."""
        return cls(currency, expected, settled, expected if due else ZERO, covered if due else ZERO)

    def __add__(self, other: "Fees") -> "Fees":
        if other.currency != self.currency:
            raise ValueError("Deux monnaies ne s’additionnent pas")
        return Fees(self.currency, self.expected + other.expected, self.settled + other.settled, self.due + other.due, self.due_settled + other.due_settled)

    @property
    def left(self) -> Decimal:
        return max(self.expected - self.settled, ZERO)

    @property
    def late(self) -> Decimal:
        return self.due - self.due_settled

    @property
    def rate(self) -> Decimal | None:
        """Paid out of what is already to be paid. None while nothing is due: a school is not judged in September."""
        return (self.due_settled * 100 / self.due).quantize(Decimal("0.1"), ROUND_HALF_UP) if self.due else None


@dataclass(frozen=True, slots=True)
class Received:
    """Money that really came in, by business day of the cash desks, cancellations taken away."""
    currency: str
    today: Decimal = ZERO
    week: Decimal = ZERO
    month: Decimal = ZERO
    year: Decimal = ZERO

    def __add__(self, other: "Received") -> "Received":
        if other.currency != self.currency:
            raise ValueError("Deux monnaies ne s’additionnent pas")
        return Received(self.currency, self.today + other.today, self.week + other.week, self.month + other.month, self.year + other.year)


@dataclass(frozen=True, slots=True)
class ClassMoney:
    id: UUID
    label: str
    section: Heading
    fees: tuple[Fees, ...]


@dataclass(frozen=True, slots=True)
class SchoolMoney:
    id: UUID
    name: str
    state: str
    year: str | None = None
    classes: tuple[ClassMoney, ...] = ()
    received: tuple[Received, ...] = ()

    @classmethod
    def read(cls, id: UUID, name: str, year: str, classes: Iterable[ClassMoney], received: Iterable[Received]) -> "SchoolMoney":
        rooms, came = tuple(classes), tuple(received)
        return cls(id, name, READ if rooms or came else NO_FEES, year, rooms, came)


@dataclass(frozen=True, slots=True)
class MoneyLine:
    """One school, one section, one class or the whole, currency by currency."""
    code: str
    label: str
    fees: tuple[Fees, ...]
    received: tuple[Received, ...] = ()

    @property
    def worst_rate(self) -> Decimal | None:
        return min((f.rate for f in self.fees if f.rate is not None), default=None)


def _added(parts: Iterable) -> tuple:
    total: dict = {}
    for p in parts:
        total[p.currency] = total[p.currency] + p if p.currency in total else p
    return tuple(total[c] for c in CURRENCIES if c in total)


def _slowest_first(lines: Iterable[MoneyLine]) -> tuple[MoneyLine, ...]:
    """The line that collects least comes first; where nothing is due yet, last."""
    return tuple(sorted(lines, key=lambda x: (x.worst_rate is None, x.worst_rate or ZERO, x.label)))


@dataclass(frozen=True, slots=True)
class MoneySynthesis:
    schools: tuple[SchoolMoney, ...]
    _rooms: tuple[ClassMoney, ...] = field(init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        object.__setattr__(self, "_rooms", tuple(c for s in self.schools for c in s.classes))

    @property
    def total(self) -> MoneyLine:
        return MoneyLine("", "Total", self._fees(self._rooms), _added(r for s in self.schools for r in s.received))

    @property
    def missing(self) -> list[SchoolMoney]:
        return [s for s in self.schools if s.state != READ]

    @property
    def years(self) -> list[str]:
        return sorted({s.year for s in self.schools if s.year}, reverse=True)

    def by_school(self) -> tuple[MoneyLine, ...]:
        return _slowest_first(MoneyLine(str(s.id), s.name, self._fees(s.classes), _added(s.received)) for s in self.schools if s.state == READ)

    def by_section(self) -> tuple[MoneyLine, ...]:
        headings = {c.section.code: c.section for c in self._rooms}
        return tuple(MoneyLine(h.code, h.label, self._fees(c for c in self._rooms if c.section.code == h.code))
                     for h in sorted(headings.values(), key=lambda h: (h.order, h.label)))

    def by_class(self) -> tuple[MoneyLine, ...]:
        return _slowest_first(MoneyLine(str(c.id), c.label, c.fees) for c in self._rooms)

    @staticmethod
    def _fees(rooms: Iterable[ClassMoney]) -> tuple[Fees, ...]:
        return _added(f for c in rooms for f in c.fees)


@dataclass(frozen=True, slots=True)
class MoneySight:
    """Opened only to an organisation that may see the money; carries its own alert."""
    payment_alert: int

    @classmethod
    def of(cls, actor: OrganisationActor) -> "MoneySight":
        actor.require(MONEY)
        return cls(actor.policy.payment_alert)

    def alarming(self, line: MoneyLine) -> bool:
        """Below the alert in either currency."""
        return line.worst_rate is not None and line.worst_rate < self.payment_alert
