"""Reductions and exemptions granted by the direction: recorded with a reason, cancelled with a reason, never erased."""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any
from uuid import UUID

from edusync.modules.finance_controls.domain.decisions import FOREIGN_CHARGE, DecisionRule
from edusync.modules.finance_controls.ports.arrangements import ChangeTrail
from edusync.modules.finance_controls.ports.decisions import Decisions, EnrollmentScope


@dataclass(slots=True)
class RecordDecisionHandler:
    school_id: UUID
    decisions: Decisions
    scope: EnrollmentScope
    audit: ChangeTrail

    def __call__(self, enrollment_id: UUID, rule: DecisionRule) -> dict[str, Any]:
        year_start = self.decisions.year_start(enrollment_id)
        if year_start is None:
            raise ValueError("Inscription annuelle introuvable pour cette décision")
        self.scope.require_enrollment(enrollment_id)
        if rule.scope_type == "CHARGE" and not self.decisions.owns_charge(enrollment_id, rule.target):
            raise ValueError(FOREIGN_CHARGE)
        # two decisions of the same pupil at the same moment: the second one is calculated on what the first one left
        self.decisions.one_at_a_time(enrollment_id)
        # Owner, 2026-11-20: without a date, a decision covers the whole school year (it used to start the day it was
        # created, so September–November stayed owed for pupils exempted in November).
        row = self.decisions.record(enrollment_id, replace(rule, effective_from=rule.effective_from or year_start))
        self.decisions.recalculate(self.school_id, enrollment_id)
        self.audit.change("CREATE_FINANCIAL_DECISION", "FinancialDecision", row["id"], None, {"enrollment_id": str(enrollment_id), "scope": rule.scope_type,
                          "kind": rule.kind, "value_type": rule.value_type, "value": str(rule.value)}, rule.reason)
        return row


@dataclass(slots=True)
class CancelDecisionHandler:
    school_id: UUID
    decisions: Decisions
    scope: EnrollmentScope
    audit: ChangeTrail

    def __call__(self, decision_id: UUID, reason: str) -> dict[str, Any]:
        reason, enrollment_id = (reason or "").strip(), self.decisions.enrollment_of(decision_id)
        if enrollment_id is None:
            raise ValueError("Décision financière active introuvable")
        self.scope.require_enrollment(enrollment_id)
        if not reason:
            raise ValueError("Le motif d'annulation est obligatoire")
        self.decisions.one_at_a_time(enrollment_id)
        row = self.decisions.cancel(decision_id, reason)
        if row is None:
            raise ValueError("Décision financière active introuvable")
        self.decisions.close_credits(decision_id, reason)
        self.decisions.recalculate(self.school_id, enrollment_id)
        self.audit.change("CANCEL_FINANCIAL_DECISION", "FinancialDecision", decision_id, {"status": "ACTIVE"}, {"status": "CANCELLED"}, reason)
        return row


@dataclass(slots=True)
class RecalculateHandler:
    school_id: UUID
    decisions: Decisions
    scope: EnrollmentScope

    def __call__(self, enrollment_id: UUID) -> list[dict[str, Any]]:
        self.scope.require_enrollment(enrollment_id)
        self.decisions.one_at_a_time(enrollment_id)
        return self.decisions.recalculate(self.school_id, enrollment_id)
