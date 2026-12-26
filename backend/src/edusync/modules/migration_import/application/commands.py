"""Carrying out an analysed batch, once: a second request gives the first answer back."""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from typing import Any
from uuid import UUID

from edusync.modules.migration_import.domain import past_payments
from edusync.modules.migration_import.domain.batches import KINDS, ImportBatch, norm, stale
from edusync.modules.migration_import.domain.people import pupil_of, staff_of
from edusync.modules.migration_import.ports.imports import BatchBook, ImportJournal, PastPaymentLedger, PeopleRegister
from edusync.shared.application.context import ActorContext
from edusync.shared.application.errors import NotFound

Result = dict[str, Any]


def _batch(book: BatchBook, kind: str, actor: ActorContext, batch_id: UUID) -> ImportBatch:
    batch = book.locked(kind, actor.school_id, batch_id)
    if batch is None:
        raise NotFound("Lot introuvable")
    return batch


def _answer(batch: ImportBatch, imported: int, **more: Any) -> Result:
    return {"batch_id": str(batch.id), "status": "EXECUTED", "imported": imported, **more}


@dataclass(slots=True)
class ImportPeopleHandler:
    book: BatchBook
    people: PeopleRegister
    journal: ImportJournal
    today: Callable[[], date] = date.today

    def pupils(self, actor: ActorContext, batch_id: UUID, *, accept_warnings: bool, key: str | None = None) -> Result:
        batch = _batch(self.book, "students", actor, batch_id)
        if batch.done:
            return _answer(batch, batch.importable, replayed=True)
        batch.check_ready(accept_warnings, errors="Corrigez les lignes en erreur puis analysez de nouveau le fichier",
                          warnings="Des avertissements existent ; confirmation explicite requise")
        imported = []
        for row in self.book.rows("students", actor.school_id, batch_id):
            n = row.data
            # another batch may have imported the same pupils since this one was analysed
            if not row.doubtful and self.people.pupil_exists(actor.school_id, norm(n.get("last_name")), norm(n.get("middle_name")), norm(n.get("first_name"))):
                raise stale()
            pupil = pupil_of(actor.school_id, batch.academic_year_id, n, self.today())
            self.people.add_pupil(row.id, pupil)
            imported.append(str(pupil.student.id))
        self.book.close("students", batch_id)
        self.journal.executed(actor, "students", batch_id, key=key, event={"imported": len(imported)},
                              audit={"imported": len(imported), "accept_warnings": accept_warnings, "separate_households_confirmed": True})
        return _answer(batch, len(imported), student_ids=imported[:50])

    def staff(self, actor: ActorContext, batch_id: UUID, *, accept_warnings: bool) -> Result:
        batch = _batch(self.book, "staff", actor, batch_id)
        if batch.done:
            return _answer(batch, batch.importable, replayed=True)
        batch.check_ready(accept_warnings)
        rows = self.book.rows("staff", actor.school_id, batch_id)
        for row in rows:
            if self.people.employee_exists(actor.school_id, row.data["employee_no"]):
                raise stale()
            self.people.add_staff(row.id, staff_of(actor.school_id, row.data))
        self.book.close("staff", batch_id)
        self.journal.executed(actor, "staff", batch_id, audit={"imported": len(rows)}, event={"batch_id": str(batch_id), "imported": len(rows)})
        return _answer(batch, len(rows), replayed=False)


@dataclass(slots=True)
class ImportPastPaymentsHandler:
    book: BatchBook
    ledger: PastPaymentLedger
    journal: ImportJournal

    def execute(self, actor: ActorContext, batch_id: UUID, *, accept_warnings: bool) -> Result:
        kind = "finance-history"
        batch = _batch(self.book, kind, actor, batch_id)
        if batch.done:
            return _answer(batch, batch.importable, replayed=True, cash_created=False)
        batch.check_ready(accept_warnings)
        rows = self.book.rows(kind, actor.school_id, batch_id)
        for row in rows:
            n, noted = row.data, False
            for part in past_payments.parts_of(row):
                past_payments.check_fits(part, self.ledger.charge(actor.school_id, part.charge_id))
                if n.get("reference") and not row.doubtful and self.ledger.reference_known(actor.school_id, n["reference"], part.amount, n["currency"]):
                    raise stale("référence déjà reprise")
                settled = self.ledger.settle(actor.school_id, row, part, reason=past_payments.reason_of(n), by=actor.user_id)
                if not noted:
                    self.ledger.note(actor.school_id, batch_id, row, part.charge_id, settled)
                    noted = True
        self.book.close(kind, batch_id)
        self.journal.executed(actor, kind, batch_id, audit={"imported": len(rows), "cash_created": False, "receipt_created": False},
                              event={"batch_id": str(batch_id), "imported": len(rows), "cash_created": False})
        return _answer(batch, len(rows), replayed=False, cash_created=False, receipt_created=False)


@dataclass(slots=True)
class CancelImportHandler:
    book: BatchBook
    journal: ImportJournal

    def execute(self, actor: ActorContext, kind: str, batch_id: UUID, reason: str) -> None:
        if kind not in KINDS:
            raise NotFound("Type d’import inconnu")
        batch = self.book.locked(kind, actor.school_id, batch_id)
        if batch is None:
            raise NotFound("Lot d’import introuvable")
        batch.check_can_cancel()
        if batch.status != "CANCELLED":
            self.book.cancel(kind, actor.school_id, batch_id)
        self.journal.cancelled(actor, kind, batch_id, reason)
