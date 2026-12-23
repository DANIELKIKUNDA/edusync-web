"""Atomic enrollment (owner report 2026-11-06): pupils, charges AND payment of the enrollment conditions in one transaction.
Any refusal (unpaid conditions, validation, cash closed) rolls the whole family back: no pupil, no family, no charge."""
from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any, Callable, Mapping
from uuid import UUID

from edusync.modules.schooling.application.use_cases import SchoolingService
from edusync.modules.schooling.domain.admission import ConditionsNotPaid, basket_lines, child_conditions, covers, exemption_of, family_conditions, fmt_totals
from edusync.modules.schooling.ports.admission import AdmissionDesk
from edusync.shared.user_messages import to_french


@dataclass(slots=True)
class EnrollFamily:
    form: Mapping[str, Any]                     # household and children, as the form sends them
    key: str
    at: str
    waivers: dict[int, dict[str, Any]] = field(default_factory=dict)
    settle: bool = True                         # False: only what the conditions would ask (preview, dossier)


@dataclass(slots=True)
class EnrollFamilyHandler:
    service: SchoolingService
    desk: AdmissionDesk
    user_id: UUID
    may_waive: bool
    may_collect: bool
    finance: bool = True                        # a school without the finance module: no charge, no condition to pay

    def __call__(self, command: EnrollFamily) -> dict[str, Any]:
        children = [dict(c) for c in command.form["children"]]
        waivers = self._waivers(children, command)
        household = {k: command.form[k] for k in ("family_id", "household_query", "household_confidence", "primary_guardian", "additional_guardians", "admission_notes")}
        payload = self.service.enroll_family_batch(**household, children=children)
        enrollments = [UUID(str(e)) for e in payload.get("enrollment_ids", [])]
        # Desktop generate_charges_for_enrollment: a validated enrollment receives the due charges of its class schedule.
        payload["charges_created"] = sum(self.desk.charge(e) for e in enrollments) if self.finance else 0
        payload["conditions"] = due = self._conditions(enrollments, children, waivers)
        payload["waivers"] = [{"index": i, **w} for i, w in sorted(waivers.items())]
        if command.settle:
            basket = self._settle(command, UUID(payload["family_id"]), due)
            if basket is not None:
                payload["admission_payment"] = basket
        return payload

    def _waivers(self, children: list[dict[str, Any]], command: EnrollFamily) -> dict[int, dict[str, Any]]:
        waivers = dict(command.waivers)
        for i, child in enumerate(children):
            reason = (child.pop("condition_waiver", None) or "").strip()
            if reason and i not in waivers:
                if not self.may_waive:
                    raise PermissionError("La dérogation aux conditions d’inscription est accordée par la direction : enregistrez un dossier en attente pour qu’elle l’accorde.")
                waivers[i] = {"reason": reason, "by": str(self.user_id), "at": command.at}
        return waivers

    def _conditions(self, enrollments: list[UUID], children: list[dict[str, Any]], waivers: dict[int, dict[str, Any]]) -> dict[str, Any]:
        policy = self.desk.policy()
        return family_conditions([child_conditions(i, e, self.desk.pupil(e), self.desk.due(e) if self.finance else {}, exemption_of(children[i], policy, waivers.get(i)))
                                  for i, e in enumerate(enrollments)])

    def _settle(self, command: EnrollFamily, family_id: UUID, due: dict[str, Any]) -> dict[str, Any] | None:
        if due["blocked"]:
            raise ConditionsNotPaid(due["blocked_message"])
        if not due["requires_payment"]:
            return None
        totals, payment = {k: Decimal(v) for k, v in due["totals"].items()}, command.form.get("payment")
        if payment is None:
            raise ConditionsNotPaid(f"Conditions d’inscription à payer : {fmt_totals(totals)}. Aucun enfant n’a été inscrit : encaissez ces frais à l’étape « Paiement », ou enregistrez un dossier en attente de paiement.")
        if not self.may_collect:
            raise PermissionError("Vous ne pouvez pas encaisser : enregistrez un dossier en attente, le caissier encaissera et inscrira en une seule opération.")
        basket = self.desk.collect(family_id, basket_lines(due), f"{command.key}:admission", payment["mode"], payment["reference"])
        if not covers(basket, totals):
            raise ConditionsNotPaid("Paiement incomplet des conditions d’inscription : aucun enfant n’a été inscrit.")
        return basket


def admission_pack(classes: list[dict[str, Any]], policy: Mapping[str, Any], conditions_of: Callable[[UUID], dict[str, Any]]) -> dict[str, Any]:
    """What a NEW pupil must pay at enrollment, class by class, for a device that will work without network."""
    items = []
    for c in classes:
        line = {"class_id": str(c["id"]), "class_label": c["label"]}
        try:
            child = (conditions_of(c["id"]).get("children") or [{}])[0]
        except Exception as exc:  # a class that refuses new pupils (closed, full…) is marked, never guessed
            items.append({**line, "available": False, "reason": to_french(str(exc))[:240], "items": [], "totals": {}, "missing": [], "configured": False})
            continue
        items.append({**line, "available": True, "items": [{k: i[k] for k in ("label", "currency", "amount")} for i in child.get("items", [])],
                      "totals": child.get("totals", {}), "missing": child.get("missing", []), "configured": bool(child.get("configured"))})
    return {"classes": items, "policy": {k: bool(policy.get(k)) for k in ("conditions_exempt_staff_children", "conditions_exempt_benefit_beneficiaries")}}
