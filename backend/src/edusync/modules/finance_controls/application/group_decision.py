"""« Exonérer en une seule passe tous les enfants des agents (par exemple des frais de l'État) » (propriétaire, 20/11/2026).

One traceable decision per child and per fee, exactly as if made one by one, after a preview that lists the children and flags
those who already have the same decision."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any
from uuid import UUID

from edusync.modules.finance_controls.domain.decisions import DecisionRule, Invalid
from edusync.modules.finance_controls.ports.arrangements import ChangeTrail
from edusync.modules.finance_controls.ports.decisions import Decisions, GroupTargets


@dataclass(frozen=True, slots=True)
class DecideForGroup:
    group: str
    kind: str
    fee_codes: tuple[str, ...]
    value_type: str
    value: Decimal
    currency: str
    effective_from: date | None
    reason: str
    execute: bool                           # False: the preview, nothing is written


@dataclass(slots=True)
class DecideForGroupHandler:
    school_id: UUID
    targets: GroupTargets
    decisions: Decisions
    audit: ChangeTrail

    def __call__(self, command: DecideForGroup) -> dict[str, Any]:
        codes = sorted({x.strip().upper() for x in command.fee_codes if x and x.strip()})
        if not codes:
            raise Invalid("Choisissez au moins un frais")
        year = self.targets.current_year()
        if year is None:
            raise ValueError("Année scolaire introuvable")
        fees = self.targets.fee_labels(codes)
        missing = [x for x in codes if x not in fees]
        if missing:
            raise Invalid("Frais inconnu : " + ", ".join(missing))
        if command.execute:
            self.decisions.one_at_a_time("group")                # « Enregistrer » pressed twice: the second one finds them « déjà faites »
        start = command.effective_from or year["start_date"]
        children = self.targets.staff_children(year["id"])
        known = self.targets.already_decided([c["enrollment_id"] for c in children], codes)
        plan = [{"enrollment_id": str(c["enrollment_id"]), "student": c["student"], "class_label": c["class_label"], "fee_code": code, "fee_label": fees[code],
                 "status": "ALREADY" if (str(c["enrollment_id"]), code) in known else "NEW"} for c in children for code in codes]
        created = self._record(command, [p for p in plan if p["status"] == "NEW"], start) if command.execute else 0
        return {"effective_date": str(start), "children": len(children), "items": plan, "created": created}

    def _record(self, command: DecideForGroup, wanted: list[dict[str, Any]], start: date) -> int:
        touched: dict[str, dict[str, Any]] = {}
        for p in wanted:
            try:
                rule = DecisionRule.of(kind=command.kind, scope_type="FEE_CODE", target=p["fee_code"], value_type=command.value_type, value=command.value,
                                       currency=command.currency, reason=command.reason, reference="Décision groupée — enfants du personnel", effective_from=start)
            except ValueError as e:
                raise ValueError(f"{p['student']} — {p['fee_label']} : {e}") from e
            row = self.decisions.record(UUID(p["enrollment_id"]), rule)
            self.audit.change("CREATE_FINANCIAL_DECISION", "FinancialDecision", row["id"], None, {"enrollment_id": p["enrollment_id"], "scope": "FEE_CODE",
                              "fee": p["fee_code"], "kind": rule.kind, "group": command.group}, rule.reason)
            touched[p["enrollment_id"]] = p
        for enrollment_id in touched:                            # once per child, whatever the number of fees
            self.decisions.recalculate(self.school_id, UUID(enrollment_id))
        return len(wanted)
