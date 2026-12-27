"""The money of an organisation, reading side only: the whole, then one school. The rules are in the domain."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any
from uuid import UUID

from edusync.modules.organisations.domain.members import OrganisationActor
from edusync.modules.organisations.domain.money import NO_FINANCE, WHY_NO_MONEY, Fees, MoneyLine, MoneySight, MoneySynthesis, Received, SchoolMoney
from edusync.modules.organisations.domain.policy import MONEY
from edusync.modules.organisations.ports.reading import Portfolio, Row, SchoolAccounts
from edusync.shared.application.errors import NotFound


def _fees(f: Fees) -> dict[str, Any]:
    return {"currency": f.currency, "expected": str(f.expected), "settled": str(f.settled), "left": str(f.left), "due": str(f.due), "due_settled": str(f.due_settled),
            "late": str(f.late), "rate": None if f.rate is None else float(f.rate)}


def _received(r: Received) -> dict[str, str]:
    return {"currency": r.currency, "today": str(r.today), "week": str(r.week), "month": str(r.month), "year": str(r.year)}


def _line(x: MoneyLine, sight: MoneySight) -> dict[str, Any]:
    return {"code": x.code, "label": x.label, "fees": [_fees(f) for f in x.fees], "received": [_received(r) for r in x.received], "alarming": sight.alarming(x)}


@dataclass(slots=True)
class MoneyQueries:
    portfolio: Portfolio
    accounts: SchoolAccounts
    actor: OrganisationActor

    def whole(self) -> dict[str, Any]:
        sight, schools = MoneySight.of(self.actor), list(self.portfolio.schools(self.actor.organisation_id))
        money = MoneySynthesis(tuple(self._read(schools)))
        return {**self._synthesis(money, sight), "schools": len(schools), "by_school": [_line(x, sight) for x in money.by_school()],
                "missing": [{"id": str(s.id), "name": s.name, "why": WHY_NO_MONEY[s.state]} for s in money.missing]}

    def school(self, school_id: UUID) -> dict[str, Any]:
        sight, found = MoneySight.of(self.actor), self.portfolio.school(self.actor.organisation_id, school_id)
        if found is None:
            raise NotFound("École introuvable dans votre organisation")
        money = MoneySynthesis(tuple(self._read([found])))
        one = money.schools[0]
        return {**self._synthesis(money, sight), "school": {"id": str(one.id), "name": one.name}, "missing": WHY_NO_MONEY.get(one.state),
                "classes": [_line(x, sight) for x in money.by_class()]}

    def _read(self, schools: list[Row]) -> list[SchoolMoney]:
        """A school without the finance part is not even asked."""
        open_ = [s for s in schools if MONEY in self.actor.sees_at(s["modules"])]
        read = {m.id: m for m in self.accounts.of(open_)}
        return [read.get(s["id"]) or SchoolMoney(s["id"], s["name"], NO_FINANCE) for s in schools]

    def _synthesis(self, money: MoneySynthesis, sight: MoneySight) -> dict[str, Any]:
        return {"organisation": self.actor.organisation_name, "payment_alert": sight.payment_alert, "years": money.years, "total": _line(money.total, sight),
                "by_section": [_line(x, sight) for x in money.by_section()]}
