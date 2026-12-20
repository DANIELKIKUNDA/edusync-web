"""Plan de paiement d'un élève (propriétaire, 07/12/2026) : la famille apporte un montant fixe à chaque passage (ex. 69 000 FC)
jusqu'à un mois de fin facultatif. Décidé par la direction ; la caisse pré-remplit le montant et le répartit seule."""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any
from uuid import UUID

from edusync.modules.finance_controls.domain.arrangements import NotFound, PaymentPlan, clear_reason, detect, owed_by_plan
from edusync.modules.finance_controls.ports.arrangements import ChangeTrail, PaymentPlans, PupilScope


@dataclass(slots=True)
class PaymentPlanQueries:
    plans: PaymentPlans

    def of_student(self, student_id: UUID, scope: PupilScope) -> dict[str, Any]:
        scope.require_pupil(student_id)
        enrollment = self.plans.current_enrollment(student_id)
        if enrollment is None:
            return {"enrollment_id": None, "item": None}
        # what the family already paid (reprise, hors caisse, caisse) and the rhythm EduSync recognises in it
        passages = self.plans.passages([enrollment.id]).get(str(enrollment.id), [])
        monthly = {currency: due for (_, currency), due in self.plans.monthly_dues([enrollment.id]).items()}
        return {"enrollment_id": str(enrollment.id), "item": self.plans.current(enrollment.id), "owed": owed_by_plan(self.plans.charges(enrollment.id)),
                "passages": passages, "suggestion": detect(passages, monthly),
                "year_start": str(enrollment.year_start) if enrollment.year_start else None, "year_end": str(enrollment.year_end) if enrollment.year_end else None}

    def suggestions(self) -> list[dict[str, Any]]:
        """« Plans détectés » : les familles de l'année en cours qui paient déjà à leur propre rythme, sans plan enregistré. La
        direction les enregistre d'un clic ; rien n'est créé tout seul."""
        pupils = self.plans.pupils_without_plan()
        ids = [p["enrollment_id"] for p in pupils]
        passages, monthly = self.plans.passages(ids), defaultdict(dict)
        for (enrollment_id, currency), due in self.plans.monthly_dues(ids).items():
            monthly[enrollment_id][currency] = due
        found = []
        for p in pupils:
            key = str(p["enrollment_id"])
            rhythm = detect(passages.get(key, []), monthly.get(key, {}))
            if rhythm:
                found.append({"enrollment_id": key, "student_id": str(p["student_id"]), "student": p["student"], "class_label": p["class_label"], **rhythm})
        return found


@dataclass(frozen=True, slots=True)
class SetPaymentPlan:
    student_id: UUID
    amount: Decimal
    currency: str
    start_month: str | None                 # the month the family started paying at this rhythm (reprise: often September)
    until_month: str | None
    reason: str


@dataclass(slots=True)
class SetPaymentPlanHandler:
    """Sets or replaces the plan: the plan in force is ended, never erased."""
    plans: PaymentPlans
    scope: PupilScope
    audit: ChangeTrail
    today: date

    def __call__(self, command: SetPaymentPlan) -> dict[str, Any]:
        self.scope.require_pupil(command.student_id)
        enrollment = self.plans.current_enrollment(command.student_id)
        if enrollment is None:
            raise NotFound("Cet élève n'a pas d'inscription validée dans l'année en cours")
        plan = PaymentPlan.of(command.amount, command.currency, command.start_month, command.until_month, today=self.today, enrollment=enrollment)
        reason, old = clear_reason(command.reason), self.plans.current(enrollment.id)
        if old:
            self.plans.end(old["id"], "Remplacé par un nouveau plan")
        plan_id = self.plans.open(enrollment.id, plan, reason)
        if plan_id is None:
            raise ValueError("Un autre plan vient d'être enregistré pour cet élève : rouvrez sa fiche")
        done = {"id": str(plan_id), "enrollment_id": str(enrollment.id), "amount": str(plan.amount), "currency": plan.currency,
                "until_month": command.until_month, "start_month": command.start_month}
        self.audit.change("SET_PAYMENT_RHYTHM", "Enrollment", enrollment.id, old, done, reason)
        return done


@dataclass(slots=True)
class EndPaymentPlanHandler:
    plans: PaymentPlans
    scope: PupilScope
    audit: ChangeTrail

    def __call__(self, plan_id: UUID, reason: str) -> dict[str, Any]:
        pupil = self.plans.pupil_of(plan_id)
        if pupil is None:
            raise NotFound("Plan introuvable ou déjà terminé")
        self.scope.require_pupil(pupil["student_id"])
        reason = clear_reason(reason)
        if not self.plans.end(plan_id, reason):
            raise NotFound("Plan introuvable ou déjà terminé")
        self.audit.change("END_PAYMENT_RHYTHM", "Enrollment", pupil["enrollment_id"], {"rhythm_id": str(plan_id), "active": True}, {"active": False}, reason)
        return {"id": str(plan_id), "ended": True}
