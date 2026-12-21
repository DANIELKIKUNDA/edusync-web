"""Who will settle: one fee (family at the cash desk, payroll, third party) or the whole enrollment. A plan, never a payment."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any
from uuid import UUID

from edusync.modules.finance_controls.domain.arrangements import NotFound
from edusync.modules.finance_controls.domain.decisions import check_payer, check_planned_settlement, money
from edusync.modules.finance_controls.ports.arrangements import ChangeTrail
from edusync.modules.finance_controls.ports.decisions import EnrollmentScope, Responsibilities


@dataclass(frozen=True, slots=True)
class PlanSettlement:
    charge_id: UUID
    settler: str
    amount: Decimal
    name: str | None
    reference: str | None
    reason: str


@dataclass(slots=True)
class PlanSettlementHandler:
    """Never above what really remains of the fee; a new plan replaces the one in force, which stays readable."""
    responsibilities: Responsibilities
    scope: EnrollmentScope
    audit: ChangeTrail

    def __call__(self, command: PlanSettlement) -> dict[str, Any]:
        settler, amount, reason = command.settler.strip().upper(), money(command.amount), command.reason.strip()
        check_planned_settlement(settler, amount, reason)
        charge = self.responsibilities.lock_charge(command.charge_id)
        if charge is None:
            raise ValueError("Charge, montant et motif sont obligatoires")
        self.scope.require_charge(command.charge_id)
        if amount > self.responsibilities.remaining(command.charge_id):
            raise ValueError("La responsabilité prévue ne peut pas dépasser le restant réel de ce frais")
        row, old = self.responsibilities.replace_planned(charge, settler, amount, (command.name or "").strip() or None, (command.reference or "").strip() or None, reason)
        self.audit.change("SET_CHARGE_RESPONSIBILITY", "ChargeResponsibility", row["id"], old,
                          {"charge_id": str(command.charge_id), "type": settler, "planned_amount": str(amount)}, reason)
        return row


@dataclass(frozen=True, slots=True)
class SetPayer:
    enrollment_id: UUID
    payer: str
    label: str | None
    start: date
    until: date | None
    notes: str | None


@dataclass(slots=True)
class SetPayerHandler:
    responsibilities: Responsibilities
    scope: EnrollmentScope

    def __call__(self, command: SetPayer) -> dict[str, Any]:
        check_payer(command.payer, command.start, command.until)
        self.scope.require_enrollment(command.enrollment_id)
        row = self.responsibilities.set_payer(command.enrollment_id, command.payer, command.label, command.start, command.until, command.notes)
        if row is None:
            raise NotFound("Inscription introuvable")
        return row
