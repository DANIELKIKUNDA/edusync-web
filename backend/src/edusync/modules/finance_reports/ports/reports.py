"""Financial reports: what the commands and the queries need from the outside."""
from __future__ import annotations

from datetime import date
from typing import Any, Iterable, Mapping, Protocol
from uuid import UUID


class Templates(Protocol):
    def enabled(self) -> list[dict[str, Any]]: ...

    def by_code(self, code: str) -> dict[str, Any] | None: ...

    def add(self, code: str, label: str, description: str | None, scope_mode: str, sections: list[str]) -> dict[str, Any] | None:
        """None when this code is already taken in the school."""

    def collections(self, start: date, end: date, currency: str, *, own_cash_only: bool) -> list[dict[str, Any]]:
        """What was collected per fee, in the classes this person may see; reversed payments never count."""


class PeriodicRows(Protocol):
    def report_rows(self, school_id: UUID, *, start_date: date, end_date: date, profile_code: str, scopes: Any = None) -> dict[str, Any]: ...

    def cash_ledger(self, school_id: UUID, *, start_date: date, end_date: date) -> dict[str, Any]: ...


class ReportRegister(Protocol):
    """The official numbers: one per report, never given twice."""

    def hold(self, request_key: str) -> None:
        """The same request sent twice at the same moment is handled one after the other."""

    def issued_for(self, request_key: str) -> dict[str, Any] | None: ...

    def register(self, request: Any, report: Mapping[str, Any]) -> dict[str, Any]: ...

    def attach(self, report_id: str, generation_id: str) -> None: ...


class OfficialArchive(Protocol):
    def store(self, data: bytes, *, document_code: str, title: str, file_name: str) -> str: ...

    def read(self, object_key: str) -> bytes: ...


class ReportTrail(Protocol):
    def record(self, action: str, entity_type: str, entity_id: Any, facts: dict[str, Any]) -> None: ...


class ReportHistory(Protocol):
    def official(self) -> list[dict[str, Any]]: ...

    def archived(self, capabilities: Iterable[str]) -> list[dict[str, Any]]:
        """Financial PDFs archived in Documents without an official number."""


class YearAccounts(Protocol):
    """Every pupil of a year the reader may see, with the months of his account (« Compte de l'élève »)."""
    def year_accounts(self, school_id: UUID, year_id: UUID, scopes: Any = None) -> list[dict[str, Any]]: ...
