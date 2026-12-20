"""Queries on the pupils' accounts at the cash desk (read side: no command uses them to decide about money)."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Sequence
from uuid import UUID

from edusync.modules.finance_checkout.domain.account import open_lines
from edusync.modules.finance_checkout.ports.accounts import AccountReader

PUPILS_WITHOUT_NETWORK = 3000


@dataclass(slots=True)
class PupilAccounts:
    reader: AccountReader

    def balances(self, enrollment_ids: Sequence[UUID]) -> dict[UUID, list[dict[str, Any]]]:
        charges, required = self.reader.charges(enrollment_ids), self.reader.required_at_enrollment(enrollment_ids)
        return {e: open_lines(charges.get(e, ()), required.get(e, ())) for e in enrollment_ids}

    def balance(self, enrollment_id: UUID) -> list[dict[str, Any]]:
        return self.balances([enrollment_id])[enrollment_id]

    def without_network(self) -> dict[str, Any]:
        """Owner decision 2026-10-25 (« le système doit fonctionner sans internet puis synchroniser »): the pupils of the active
        year, what each may pay with the SAME rule as the balance, and the payment plans of the families (07/12/2026)."""
        people = self.reader.pupils_of_the_year(PUPILS_WITHOUT_NETWORK)
        balances = self.balances([p["enrollment_id"] for p in people])
        return {"people": people, "balances": {str(e): lines for e, lines in balances.items()}, "rhythms": self.reader.payment_plans()}
