"""Where the batches are kept, and where the imported people and payments go."""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any, Protocol
from uuid import UUID

from edusync.modules.migration_import.domain.batches import ImportBatch, ImportRow
from edusync.modules.migration_import.domain.past_payments import PastPayment
from edusync.modules.migration_import.domain.people import ImportedPupil
from edusync.modules.personnel.domain.models import StaffMember
from edusync.shared.application.context import ActorContext

Row = Mapping[str, Any]


class BatchBook(Protocol):
    def locked(self, kind: str, school_id: UUID, batch_id: UUID) -> ImportBatch | None: ...
    def rows(self, kind: str, school_id: UUID, batch_id: UUID) -> list[ImportRow]:
        """The importable lines, in the order of the file, locked."""

    def close(self, kind: str, batch_id: UUID) -> None: ...
    def cancel(self, kind: str, school_id: UUID, batch_id: UUID) -> None: ...

    def recent_students(self, school_id: UUID, limit: int) -> Sequence[Row]: ...
    def history(self, kind: str, school_id: UUID, limit: int, offset: int) -> tuple[int, Sequence[Row]]: ...
    def report(self, kind: str, school_id: UUID, batch_id: UUID) -> tuple[Row | None, Sequence[Row]]: ...
    def history_line(self, school_id: UUID, row_id: UUID) -> Row | None: ...


class PeopleRegister(Protocol):
    def pupil_exists(self, school_id: UUID, last_name: str, middle_name: str, first_name: str) -> bool: ...
    def add_pupil(self, row_id: UUID, pupil: ImportedPupil) -> None: ...
    def employee_exists(self, school_id: UUID, employee_no: str) -> bool: ...
    def add_staff(self, row_id: UUID, member: StaffMember) -> None: ...


class PastPaymentLedger(Protocol):
    def charge(self, school_id: UUID, charge_id: str) -> Row | None:
        """What is owed and already settled, locked until the end of the import."""

    def reference_known(self, school_id: UUID, reference: str, amount: Any, currency: str) -> bool: ...
    def settle(self, school_id: UUID, row: ImportRow, part: PastPayment, *, reason: str, by: UUID) -> UUID: ...
    def note(self, school_id: UUID, batch_id: UUID, row: ImportRow, charge_id: str, settlement_id: UUID) -> None:
        """One line of the ledger for one line of the file."""


class ImportJournal(Protocol):
    def executed(self, actor: ActorContext, kind: str, batch_id: UUID, *, audit: dict[str, Any], event: dict[str, Any], key: str | None = None) -> None: ...
    def cancelled(self, actor: ActorContext, kind: str, batch_id: UUID, reason: str) -> None: ...


class Suggestions(Protocol):
    def history_suggestions(self, school_id: UUID, *, matricule: str, year_label: str | None) -> list[dict[str, Any]]: ...
