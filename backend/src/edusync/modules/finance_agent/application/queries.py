"""The two reads of the agent: the families to contact, and what this person has to do today."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any
from uuid import UUID

from edusync.modules.finance_agent.domain import today as day
from edusync.modules.finance_agent.domain.families import sort_out
from edusync.modules.finance_agent.domain.letter import write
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
        lists, may_act = self._look(now)[0], RECORD in self.rights
        if may_act:                                    # whoever only reads the list writes to nobody
            self._write_letters(lists, now.date())
        return {"as_of": now.date().isoformat(), "may_record": may_act, **lists}

    def _write_letters(self, lists: dict[str, list[dict[str, Any]]], today: date) -> None:
        """The letter ready to be read again and sent by the person. None while a promise runs: the family keeps its word."""
        if not any(lists[name] for name in ("call", "tried", "dispute")):
            return
        school, year = self.facts.school(), self.facts.year()
        amounts = lambda rows: {a["currency"]: Decimal(a["remaining"]) for a in rows}            # noqa: E731
        for name in ("call", "tried", "dispute"):
            for f in lists[name]:
                f["message"] = write(school, today=today, year_label=year["label"], addressee=f["contact_name"] or f["family_name"],
                                     children=[{**c, "amounts": amounts(c["amounts"])} for c in f["children"]], total=amounts(f["amounts"]),
                                     broken_promise=date.fromisoformat(f["answer"]["promised_on"]) if f["promise_broken"] else None, disputes=name == "dispute")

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
