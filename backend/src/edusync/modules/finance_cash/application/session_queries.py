"""Queries on the cash sessions (read side)."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any, Sequence
from uuid import UUID

from edusync.modules.finance_cash.domain.session import CURRENCIES, ZERO, Movements, add_up, require_visible, statement
from edusync.modules.finance_cash.ports.sessions import SessionFilter, SessionReader, UserNames

_KINDS = {"PAIEMENT_ELEVE": "RECEIPT", "VENTE_ARTICLE": "RECEIPT", "DEPENSE_JOURNALIERE": "EXPENSE", "FONDS_ANTICIPE": "ADVANCE_FUND"}
_SHOWN = ("created_at", "reference", "amount", "currency", "payment_id", "reversed", "party", "class_label", "reason", "allocation_detail")


def with_names(operations: list[dict[str, Any]], names: UserNames) -> list[dict[str, Any]]:
    unknown = {o["user_id"] for o in operations if not o.get("user_name") and o.get("user_id")}
    if unknown:
        found = names.find(unknown)
        for o in operations:
            if not o.get("user_name") and o.get("user_id"):
                o["user_name"] = found.get(str(o["user_id"]))
    return operations


@dataclass(slots=True)
class CashSessions:
    reader: SessionReader
    names: UserNames
    membership_id: UUID
    sees_all: bool                          # may look at the other cashiers' sessions

    def _statements(self, sessions: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
        moved = self.reader.movements([s["id"] for s in sessions]) if sessions else {}
        return [statement(s, moved.get(s["id"], Movements())) for s in sessions]

    def _with_cashier(self, statements: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """The cashier is the person who opened the session."""
        openers = self.reader.openers([s["id"] for s in statements]) if statements else {}
        names = self.names.find(set(openers.values())) if openers else {}
        for s in statements:
            s["cashier_name"] = names.get(str(openers.get(s["id"]))) or "—"
        return statements

    def current(self) -> dict[str, Any] | None:
        session = self.reader.current(self.membership_id)
        return self._statements([session])[0] if session else None

    def history(self, day: date | None) -> list[dict[str, Any]]:
        return self._statements(self.reader.of_day(day, None if self.sees_all else self.membership_id)[::-1])

    def day_summary(self, day: date | None) -> dict[str, Any]:
        sessions, given_back = self._statements(self.reader.of_day(day)), self.reader.reversals_by_direction(day)
        totals = add_up(sessions, ("opening", "receipts", "expenses", "reversals", "expected_cash"))
        for currency in CURRENCIES:
            totals[currency]["supervisor_reversals"] = given_back.get(currency, ZERO)
            totals[currency]["expected_cash"] -= totals[currency]["supervisor_reversals"]
        return {"open_count": sum(s["status"] == "OPEN" for s in sessions), "closed_count": sum(s["status"] == "CLOSED" for s in sessions),
                "currencies": {c: {k: str(v) for k, v in t.items()} for c, t in totals.items()}, "sessions": sessions}

    def _visible(self, session_id: UUID) -> dict[str, Any]:
        return dict(require_visible(self.reader.find(session_id), self.membership_id, sees_all=self.sees_all))

    def journal(self, session_id: UUID) -> dict[str, Any]:
        session = self._visible(session_id)
        items = [{**{k: o.get(k) for k in _SHOWN}, "kind": _KINDS.get(o["source"], o["source"])} for o in self.reader.operations(session_id)]
        return {"session": self._statements([session])[0], "items": items}

    def by_fee(self, session_id: UUID) -> list[dict[str, Any]]:
        self._visible(session_id)
        return self.reader.by_fee(session_id)

    def page(self, start: date, end: date, *, status: str | None, membership_id: UUID | None, limit: int, offset: int) -> tuple[int, list[dict[str, Any]]]:
        wanted = SessionFilter(start, end, status, membership_id if self.sees_all else self.membership_id)
        total, sessions = self.reader.page(wanted, limit, offset)
        return total, self._with_cashier(self._statements(sessions))

    def export(self, session_id: UUID) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        """The session with its cashier, and its movements with who made them."""
        session = self._with_cashier(self._statements([self._visible(session_id)]))[0]
        return session, with_names(self.reader.operations(session_id), self.names)


def journal_totals(session: dict[str, Any]) -> list[dict[str, str]]:
    """The totals printed under the journal; a currency that never moved is left out."""
    totals = []
    for currency in CURRENCIES:
        figures = session[currency.lower()]
        outflows = Decimal(figures["expenses"]) + Decimal(figures["reversals"])
        if Decimal(figures["receipts"]) or outflows or Decimal(figures["opening"]):
            totals.append({"currency": currency, "entries": figures["receipts"], "outflows": str(outflows), "net": figures["expected_cash"]})
    return totals
