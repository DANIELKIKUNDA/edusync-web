"""Commands « annuler ou rembourser un paiement » and « corriger l'élève d'un paiement »."""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Any
from uuid import UUID

from edusync.modules.finance_cash.domain.correction import (STATUS, Corrector, NotFound, reassignment_authority, reassignment_reason, reversal_authority,
                                                            reversal_reason, spread)
from edusync.modules.finance_cash.ports.operations import ChangeTrail, CorrectionLedger, SupervisionNotice


def _payment(ledger: CorrectionLedger, payment_id: UUID, already: str) -> dict[str, Any]:
    payment = ledger.payment(payment_id)
    if not payment:
        raise NotFound("Paiement introuvable")
    if ledger.already_corrected(payment_id):
        raise ValueError(already)
    return payment


@dataclass(frozen=True, slots=True)
class ReversePayment:
    payment_id: UUID
    kind: str                               # ANNULATION or REMBOURSEMENT
    reason: str


@dataclass(slots=True)
class ReversePaymentHandler:
    ledger: CorrectionLedger
    audit: ChangeTrail
    notice: SupervisionNotice
    who: Corrector

    def __call__(self, command: ReversePayment) -> dict[str, Any]:
        kind, reason = command.kind, reversal_reason(command.kind, command.reason)
        payment = _payment(self.ledger, command.payment_id, "Ce paiement a déjà fait l'objet d'une contre-opération")
        authority = reversal_authority(payment, self.who)
        # his own open session gives the money back; otherwise it leaves the school's money today, outside every session
        session_id, day = (payment["cash_session_id"], payment["business_date"]) if authority == "OWN" else (None, self.ledger.today())
        self.ledger.require_school_day_open(day)
        reversal_id = self.ledger.save_reversal(payment, kind, reason, authority, session_id=session_id, day=day)
        reopened = self.ledger.release_charges(command.payment_id)
        if session_id:
            self.ledger.note_reversal(session_id, command.payment_id, kind)
        done = {"id": str(reversal_id), "payment_id": str(command.payment_id), "receipt_number": payment["receipt_number"], "reversal_type": kind,
                "status": STATUS[kind], "amount": str(payment["amount"]), "currency": payment["currency"], "authority": authority,
                "business_date": day.isoformat(), "charges_reopened": reopened}
        self.audit.change(f"PAYMENT_{kind}", "FinancePayment", command.payment_id, payment,
                          {"status": done["status"], "reversal_id": done["id"], "authority": authority}, command.reason)
        self.notice.payment_reversed(done, command.reason)
        return done


@dataclass(frozen=True, slots=True)
class ReassignPayment:
    payment_id: UUID
    to_enrollment_id: UUID
    charge_ids: tuple[UUID, ...]
    reason: str


@dataclass(slots=True)
class ReassignPaymentHandler:
    """Owner, 2026-12-12: a counter-entry REAFFECTATION on the wrong payment and a NEW payment for the right pupil in the SAME session,
    at the SAME time, for the SAME amount — the day's totals never move (the money of that day is already handed over)."""
    ledger: CorrectionLedger
    audit: ChangeTrail
    who: Corrector

    def __call__(self, command: ReassignPayment) -> dict[str, Any]:
        reason, target = reassignment_reason(command.reason), command.to_enrollment_id
        payment = _payment(self.ledger, command.payment_id, "Ce paiement a déjà été annulé ou corrigé")
        authority = reassignment_authority(payment, self.who)
        if str(payment["enrollment_id"]) == str(target):
            raise ValueError("Choisissez un autre élève que celui du paiement")
        if self.ledger.pays_in_advance(command.payment_id):
            raise ValueError("Ce paiement contient une avance sur les mois futurs : annulez-le, puis encaissez à nouveau")
        if not self.ledger.pupil_exists(target):
            raise NotFound("Élève introuvable")
        plan = spread(Decimal(payment["amount"]), payment["currency"], self.ledger.dues(target, command.charge_ids), command.charge_ids)
        self.ledger.save_reversal(payment, "REAFFECTATION", reason, authority, session_id=payment["cash_session_id"], day=payment["business_date"])
        self.ledger.release_charges(command.payment_id)
        new_id, receipt = self.ledger.copy_payment(payment, target, plan)
        self.ledger.save_reassignment(payment, new_id, target, reason, authority)
        self.audit.change("PAYMENT_REASSIGNED", "FinancePayment", command.payment_id,
                          {"enrollment_id": str(payment["enrollment_id"]), "receipt_number": payment["receipt_number"]},
                          {"new_payment_id": str(new_id), "new_receipt": receipt, "to_enrollment_id": str(target), "authority": authority}, command.reason)
        return {"old_payment_id": str(command.payment_id), "old_receipt": payment["receipt_number"], "new_payment_id": str(new_id), "new_receipt": receipt,
                "amount": str(payment["amount"]), "currency": payment["currency"], "business_date": payment["business_date"].isoformat(), "authority": authority}
