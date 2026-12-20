"""Commands « ouvrir ma caisse » and « clôturer ma caisse »."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Any, Mapping

from edusync.modules.finance_cash.domain.session import Movements, refuse_if_closed_today, refuse_if_open, statement
from edusync.modules.finance_cash.ports.sessions import ClosingNotice, SessionLedger, SessionReader


@dataclass(frozen=True, slots=True)
class OpenSession:
    opening: Mapping[str, Decimal]
    confirmed_second: bool = False
    offline: bool = False                   # made without network, sent later
    made_at: datetime | None = None


@dataclass(slots=True)
class OpenSessionHandler:
    ledger: SessionLedger

    def __call__(self, command: OpenSession) -> dict[str, Any]:
        today, already = self.ledger.today(), self.ledger.open_for_update()
        refuse_if_open(already["business_date"] if already else None, today)
        refuse_if_closed_today(self.ledger.last_closing_today(), confirmed=command.confirmed_second, offline=command.offline, made_at=command.made_at)
        self.ledger.require_school_day_open(today)
        session = self.ledger.open(command.opening)
        if session is None:                 # two clicks at the same moment
            raise ValueError("Votre caisse est déjà ouverte")
        return statement(session, Movements())


@dataclass(frozen=True, slots=True)
class CloseSession:
    counted: Mapping[str, Decimal]
    note: str | None = None


@dataclass(slots=True)
class CloseSessionHandler:
    ledger: SessionLedger
    reader: SessionReader
    notice: ClosingNotice

    def __call__(self, command: CloseSession) -> dict[str, Any]:
        session = self.ledger.open_for_update()
        if not session:
            raise ValueError("Aucune caisse ouverte à clôturer")
        closed = self.ledger.close(session["id"], command.counted, command.note)
        shown = statement(closed, self.reader.movements([closed["id"]]).get(closed["id"], Movements()))
        self.notice.send(shown)
        return shown
