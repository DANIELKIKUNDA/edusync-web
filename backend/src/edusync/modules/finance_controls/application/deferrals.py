"""Report d'une obligation d'inscription (propriétaire, 29/11/2026, reprise Riziki : une famille paiera juin plus tard).

Décidé par la direction, avec motif et date limite ; le frais reste dû ; les autres mois s'encaissent ; annulable."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Any
from uuid import UUID

from edusync.modules.finance_controls.domain.arrangements import NotFound, check_deferral_date, clear_reason, fee_to_defer, still_owed
from edusync.modules.finance_controls.ports.arrangements import ChangeTrail, Deferrals, PupilScope

_ALREADY = "Ce frais est déjà reporté : annulez d’abord le report en cours"


@dataclass(slots=True)
class DeferralQueries:
    deferrals: Deferrals
    scope: PupilScope

    def of_enrollment(self, enrollment_id: UUID) -> dict[str, Any]:
        student_id = self.deferrals.student_of(enrollment_id)
        if student_id is None:
            raise NotFound("Inscription introuvable")
        self.scope.require_pupil(student_id)
        return {"items": self.deferrals.of_enrollment(enrollment_id), "deferrable": still_owed(self.deferrals.registration_due(enrollment_id)["items"])}

    def of_student(self, student_id: UUID) -> dict[str, Any]:
        """Pupil record: the enrollment of the current year, its reports and the enrollment fee that may still be deferred."""
        enrollment = self.deferrals.current_enrollment(student_id)
        if enrollment is None:
            return {"enrollment_id": None, "items": [], "deferrable": []}
        return {"enrollment_id": str(enrollment.id), **self.of_enrollment(enrollment.id)}


@dataclass(frozen=True, slots=True)
class DeferCharge:
    enrollment_id: UUID
    charge_id: UUID
    until: date
    reason: str


@dataclass(slots=True)
class DeferChargeHandler:
    deferrals: Deferrals
    scope: PupilScope
    audit: ChangeTrail
    today: date

    def __call__(self, command: DeferCharge) -> dict[str, Any]:
        enrollment = self.deferrals.enrollment(command.enrollment_id)
        if enrollment is None:
            raise NotFound("Cet élève n'a pas d'inscription validée dans l'année en cours")
        self.scope.require_pupil(enrollment.student_id)
        check_deferral_date(command.until, self.today, enrollment.year_end)
        fee = fee_to_defer(self.deferrals.registration_due(command.enrollment_id), command.charge_id)
        if self.deferrals.is_deferred(command.charge_id):
            raise ValueError(_ALREADY)
        reason = clear_reason(command.reason)
        self.deferrals.close_expired(command.charge_id)        # one open report per fee
        deferral_id = self.deferrals.open(command.charge_id, command.until, reason)
        if deferral_id is None:
            raise ValueError(_ALREADY)
        done = {"id": str(deferral_id), "charge_id": str(command.charge_id), "label": fee["label"], "balance": fee["balance"], "until_date": str(command.until)}
        self.audit.change("DEFER_ENROLLMENT_CHARGE", "FinanceCharge", command.charge_id, None, done, reason)
        return done


@dataclass(slots=True)
class EndDeferralHandler:
    deferrals: Deferrals
    scope: PupilScope
    audit: ChangeTrail

    def __call__(self, deferral_id: UUID, reason: str) -> dict[str, Any]:
        charge_id = self.deferrals.open_charge(deferral_id)
        if charge_id is None:
            raise NotFound("Report introuvable ou déjà terminé")
        self.scope.require_charge(charge_id)
        reason = clear_reason(reason)
        if not self.deferrals.end(deferral_id, reason):
            raise NotFound("Report introuvable ou déjà terminé")
        self.audit.change("END_ENROLLMENT_CHARGE_DEFERRAL", "FinanceCharge", charge_id, {"deferral_id": str(deferral_id), "active": True}, {"active": False}, reason)
        return {"id": str(deferral_id), "ended": True}
