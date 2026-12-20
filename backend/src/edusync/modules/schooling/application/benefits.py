"""Attribuer (ou retirer) un avantage à un élève DÉJÀ inscrit (propriétaire, 29/11/2026, reprise Riziki).

Jusqu'ici un avantage (Famille nombreuse, Enfant d'agent) ne se choisissait qu'à l'inscription : les élèves importés (APN,
Riziki) ne pouvaient jamais devenir « bénéficiaires ». Mêmes contrôles qu'à l'inscription :
* la politique de l'année est active (Paramètres › Avantages) ; pas deux avantages pour un même élève ;
* Famille nombreuse : le foyer atteint le seuil d'enfants inscrits ; nombre de bénéficiaires permis (par tranche si choisi) ;
* Enfant d'agent : l'élève est rattaché à un agent ; nombre d'enfants bénéficiaires par agent.
Les échéances PAS ENCORE PAYÉES reçoivent la remise de la politique (taux figé) ; une échéance déjà payée, même en partie,
n'est jamais réécrite (elle est comptée et signalée). Les décisions financières de l'élève sont recalculées ensuite.
Retirer : l'avantage est désactivé (jamais supprimé), les échéances pas encore payées reviennent au plein tarif.
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Iterable
from uuid import UUID

from edusync.modules.schooling.domain import benefits as rules
from edusync.modules.schooling.ports.admission import BenefitDesk


@dataclass(slots=True)
class BenefitCommands:
    desk: BenefitDesk

    def grant(self, student_id: UUID, kind: str, reason: str) -> dict[str, Any]:
        kind = (kind or "").upper()
        if kind not in rules.KINDS:
            raise ValueError("Avantage inconnu : Famille nombreuse ou Enfant d'agent")
        enrollment = self._enrollment(student_id)
        year = enrollment["academic_year_id"]
        source = str(enrollment["family_id"]) if kind == "LARGE_FAMILY" else str(self.desk.agent_of(student_id) or "")
        self.desk.hold(source or str(student_id))
        rules.require_can_receive(kind, enrollment["status"], self.desk.active_kinds(student_id, year))
        policy = self.desk.policy(year, kind)
        if policy is None:
            raise ValueError(f"La politique « {rules.KINDS[kind]} » n'est pas activée pour cette année (Paramètres › Avantages)")
        if kind == "LARGE_FAMILY":
            family = UUID(source)
            rules.require_large_family(policy, self.desk.family_children(family, year), self.desk.family_beneficiaries(family, year))
        elif not source:
            raise ValueError("Enfant d'agent impossible : rattachez d'abord l'élève à son agent (Personnel › Enfants)")
        else:
            rules.require_staff_child(policy, self.desk.agent_beneficiaries(UUID(source), year))
        percent, codes, fallback = rules.policy_percent(policy), rules.policy_codes(policy), policy.get("applies_to_fee_code") or rules.DEFAULT_FEE
        benefit = self.desk.add(student_id=student_id, year_id=year, kind=kind, source=source, percent=percent, fee_code=fallback, fee_codes=codes, notes=" ".join(reason.split()))
        return {"benefit": benefit, "kind": kind, "label": rules.KINDS[kind], "percent": str(percent), **self._reprice(enrollment["id"], percent, codes, fallback)}

    def end(self, student_id: UUID, kind: str, reason: str) -> dict[str, Any]:
        kind = (kind or "").upper()
        enrollment = self._enrollment(student_id)
        ended = self.desk.end(student_id, enrollment["academic_year_id"], kind, "Retiré : " + " ".join(reason.split()))
        if ended is None:
            raise LookupError("Cet élève n'a pas cet avantage cette année")
        charges = self._reprice(enrollment["id"], Decimal("0"), ended["applies_to_fee_codes"] or (), ended["applies_to_fee_code"])
        return {"benefit_id": str(ended["id"]), "kind": kind, "label": rules.KINDS.get(kind, kind), **charges}

    def _enrollment(self, student_id: UUID) -> dict[str, Any]:
        enrollment = self.desk.enrollment(student_id)
        if enrollment is None:
            raise LookupError("Cet élève n'a pas d'inscription validée dans l'année en cours")
        return enrollment

    def _reprice(self, enrollment_id: UUID, percent: Decimal, codes: Iterable[str], fallback: str | None) -> dict[str, int]:
        """Remise (ou plein tarif si percent = 0) sur les échéances actives PAS ENCORE PAYÉES couvertes par l'avantage."""
        out = {"updated": 0, "paid_kept": 0}
        codes = tuple(codes)
        for charge in self.desk.charges(enrollment_id):
            if not rules.covered(charge["fee_code"], codes, fallback):
                continue
            if Decimal(str(charge["paid_amount"] or 0)) > 0 or Decimal(str(charge["outside"] or 0)) > 0:
                out["paid_kept"] += 1                                  # déjà payée : jamais réécrite
                continue
            self.desk.discount(charge, percent)
            out["updated"] += 1
        self.desk.recalculate(enrollment_id)
        return out


@dataclass(slots=True)
class BenefitQueries:
    desk: BenefitDesk

    def of_student(self, student_id: UUID) -> dict[str, Any]:
        """Avantage de l'élève pour l'année en cours, et les avantages que l'école a activés (fiche élève)."""
        return {"items": self.desk.of_student(student_id), "enabled": self.desk.enabled_kinds()}

    def for_the_form(self, family_id: UUID | None) -> dict[str, Any]:
        """Which benefit policies are enabled this year (rate, threshold, limits) and, when the staff-child policy is on, the
        active staff members a child can be linked to. The beneficiary stays a manual choice.

        Owner request 2026-11-06: the form adapts to each school's policy. With ``family_id`` the answer also gives the
        family's enrolled children and its current large-family beneficiaries, and each agent's current beneficiaries, so
        the screen offers a benefit only when the school's rule allows it (the server still refuses anything else)."""
        year = self.desk.active_year()
        if not year:
            return {"large_family": None, "staff_child": None, "staff": []}
        fee_types, staff = self.desk.fee_types(), self.desk.policy(year["id"], "STAFF_CHILD")
        large, notice = rules.policy_for_the_form(self.desk.policy(year["id"], "LARGE_FAMILY"), fee_types), None
        if large is None:
            notice = rules.why_not_offered(year["label"], self.desk.any_large_family_policy(year["id"]))
        else:
            large["family_enrolled_children"] = self.desk.family_children(family_id, year["id"]) if family_id else 0
            large["family_beneficiaries"] = self.desk.family_beneficiaries(family_id, year["id"]) if family_id else 0
        return {"large_family": large, "large_family_notice": notice, "staff_child": rules.policy_for_the_form(staff, fee_types),
                "staff": self.desk.agents(year["id"]) if staff else []}
