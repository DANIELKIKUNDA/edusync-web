"""The two reads of the agent: the families to contact, and what this person has to do today."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any
from uuid import UUID

from edusync.modules.finance_agent.domain import today as day
from edusync.modules.finance_agent.domain.families import sort_out
from edusync.modules.finance_agent.ports.desk import AgentFacts

SEE, RECORD = "finance.recovery.tab.unpaid", "finance.recovery.contacts.record"
NOTHING: dict[str, list] = {"call": [], "waiting": [], "tried": [], "dispute": []}


@dataclass(slots=True)
class AgentQueries:
    facts: AgentFacts
    rights: frozenset[str]
    user_id: UUID

    def _look(self, now: datetime) -> tuple[dict[str, list[dict[str, Any]]], list[dict[str, Any]]]:
        year = self.facts.year()
        if year is None:
            return NOTHING, []
        today = now.date()
        rows = self.facts.fees_due(year["id"], today)
        pupils = sorted({str(r["enrollment_id"]) for r in rows})
        plans = self.facts.plans(pupils)
        return sort_out(rows, answers=self.facts.answers(year["id"]), last_paid=self.facts.last_payments(pupils), plans=plans,
                        visits=self.facts.visits(sorted(plans)) if plans else {}, covered=self.facts.covered_fees(),
                        elsewhere=self.facts.pupils_paid_by_salary(), today=today), rows

    def families(self, now: datetime) -> dict[str, Any]:
        return {"as_of": now.date().isoformat(), "may_record": RECORD in self.rights, **self._look(now)[0]}

    def today(self, now: datetime) -> dict[str, Any]:
        may, today = self.rights.__contains__, now.date()
        watches = may("finance.cash.other.read")
        found: list[day.Task | None] = []
        if may("finance.cash.close"):
            found.append(day.my_desk(self.facts.my_open_desk(), today, now.hour))
        if watches:
            found.append(day.other_desks(self.facts.desks_left_open(today)))
        if may(SEE):
            lists, rows = self._look(now)
            if may(RECORD):
                found.append(day.families(lists["call"]))
            if watches or may("finance.decisions.create"):
                found += [day.disputes(lists["dispute"]), day.classes(day.falling_classes(rows))]
        if may("finance.receipts.print"):
            found.append(day.receipts(*self.facts.receipts_waiting(None if watches else self.user_id)))
        if watches:
            found.append(day.reversals(self.facts.reversals_since(now - timedelta(days=1))))
        return {"as_of": today.isoformat(), "tasks": [t.as_dict() for t in day.choose(found)]}
