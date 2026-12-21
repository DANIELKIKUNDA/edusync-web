"""The school's cash day: the report (query), closing and reopening (commands)."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from typing import Any
from uuid import UUID

from edusync.modules.finance_cash.application.session_queries import with_names
from edusync.modules.finance_cash.domain.school_day import add_operations, is_closed, refuse_open_sessions, reopening_reason
from edusync.modules.finance_cash.ports.operations import ChangeTrail, SchoolDayLedger, SchoolDayReader, SupervisionNotice
from edusync.modules.finance_cash.ports.sessions import UserNames

_PREVIEW = ("payment_id", "party", "class_label", "allocation_detail", "amount", "currency", "reference", "reversed")


def _status(reader: SchoolDayReader, day: date) -> dict[str, Any]:
    row = reader.day(day)
    return {"status": row["status"] if row else "OPEN", "closed": is_closed(row), "closed_at": row["closed_at"] if row else None,
            "reopened_at": row["reopened_at"] if row else None, "reopen_reason": row["reopen_reason"] if row else None,
            "closure_snapshots": reader.snapshots(day)}


def day_report(reader: SchoolDayReader, day: date) -> dict[str, Any]:
    operations, (still_open, sessions) = reader.operations(day), reader.session_counts(day)
    totals, details = add_operations(operations)
    return {"day": day.isoformat(), **_status(reader, day), "open_sessions": still_open, "sessions": sessions, "totals": totals, "details": details,
            "operations": operations, "by_fee": reader.by_fee(day)}


def _without_operations(report: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in report.items() if k != "operations"}


@dataclass(slots=True)
class SchoolDays:
    reader: SchoolDayReader
    names: UserNames

    def report(self, day: date | None) -> dict[str, Any]:
        """No day: today. Every operation says who made it."""
        report = day_report(self.reader, day or self.reader.today())
        with_names(report["operations"], self.names)
        return report

    def preview(self, day: date | None) -> dict[str, Any]:
        report = day_report(self.reader, day or self.reader.today())
        payments = [{k: op.get(k) for k in _PREVIEW} for op in report["operations"] if op["source"] == "PAIEMENT_ELEVE" and op.get("payment_id")]
        return {**{k: report[k] for k in ("day", "status", "totals")}, "payments": payments}


def day_meant(reader: SchoolDayReader, made_at: datetime | None) -> date | None:
    """Owner 2026-12-06: a closure decided without network yesterday evening and sent this morning closes YESTERDAY. None: today."""
    if made_at is None:
        return None
    day = reader.day_of(made_at)
    return None if day > reader.today() else day


@dataclass(slots=True)
class CloseSchoolDayHandler:
    ledger: SchoolDayLedger
    reader: SchoolDayReader
    audit: ChangeTrail
    notice: SupervisionNotice
    school_id: UUID

    def __call__(self, day: date | None) -> dict[str, Any]:
        day = day or self.reader.today()
        row = self.ledger.lock(day)
        if is_closed(row):                  # Desktop: closing a closed day returns its summary
            return _without_operations(day_report(self.reader, day))
        refuse_open_sessions(self.reader.session_counts(day)[0])
        report = day_report(self.reader, day)
        self.ledger.close(row["id"], report["totals"], report["sessions"])
        report.update(_status(self.reader, day))
        self.audit.change("CLOSE_CASH_DAY", "CashDay", self.school_id, None, {"day": report["day"], "totals": report["totals"], "sessions": report["sessions"]})
        self.notice.day_closed(report)
        return _without_operations(report)


@dataclass(slots=True)
class ReopenSchoolDayHandler:
    ledger: SchoolDayLedger
    reader: SchoolDayReader
    audit: ChangeTrail
    school_id: UUID

    def __call__(self, reason: str) -> dict[str, Any]:
        kept, day = reopening_reason(reason), self.reader.today()
        row = self.ledger.lock(day)
        if not is_closed(row):
            raise ValueError("La caisse du jour n'est pas clôturée")
        self.ledger.reopen(row["id"], kept)
        report = day_report(self.reader, day)
        self.audit.change("REOPEN_CASH_DAY", "CashDay", self.school_id, {"closed": True}, {"closed": False, "day": report["day"]}, reason)
        return _without_operations(report)
