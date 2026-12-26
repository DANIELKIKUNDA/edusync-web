"""Rules of an enrolment, one child or a whole family: all of it is acceptable, or nothing is written."""
from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from edusync.modules.schooling.domain.benefits import policy_codes, policy_percent
from edusync.modules.schooling.domain.models import ContactStatus

Policy = Mapping[str, Any]
Scopes = Sequence[tuple[str, str | None]]

# Identity, sex and class: a school may require more, never fewer.
IRREDUCIBLE = ("last_name", "middle_name", "first_name", "gender", "class_id")
WORDS = {"last_name": "nom", "middle_name": "postnom", "first_name": "prénom", "class_id": "classe", "gender": "sexe", "birth_date": "date de naissance",
         "birth_place": "lieu de naissance", "nationality": "nationalité", "address": "adresse", "previous_school": "école de provenance"}


def required_fields(policy: Policy) -> tuple[str, ...]:
    return tuple(dict.fromkeys((*IRREDUCIBLE, *(x for x in policy.get("required_student_fields", ()) if x in WORDS))))


def check_guardian(policy: Policy, guardian: Mapping[str, Any] | None, *, known_family: bool) -> None:
    if policy.get("guardian_required_at_enrollment") and not guardian and not known_family:
        raise ValueError("Un responsable est obligatoire selon la politique d'inscription de l'école")
    if policy.get("guardian_phone_required") and guardian and not str(guardian.get("phone") or "").strip():
        raise ValueError("Le téléphone du responsable est obligatoire selon la politique de l'école")


def check_identity(position: int, child: Mapping[str, Any], required: Iterable[str]) -> None:
    for name in required:
        value = child.get(name)
        if value is None or (isinstance(value, str) and not value.strip()):
            raise ValueError(f"Enfant {position}: {WORDS.get(name, name)} obligatoire selon la politique d'inscription")


def reaches(scopes: Scopes, cls: Mapping[str, Any]) -> bool:
    """May this person enrol into this class?"""
    if any(kind == "SCHOOL" for kind, _ in scopes):
        return True
    here = {"SECTION": str(cls.get("section_code") or "").upper(), "CLASS": str(cls.get("code") or "").upper()}
    return any(kind in here and str(value or "").upper() == here[kind] for kind, value in scopes)


def check_class(position: int, cls: Mapping[str, Any] | None, year_id: Any, scopes: Scopes) -> None:
    if not cls or str(cls["academic_year_id"]) != str(year_id) or not bool(cls.get("enabled", True)):
        raise ValueError(f"Enfant {position}: classe inactive ou hors année active")
    if not reaches(scopes, cls):
        raise PermissionError(f"Enfant {position}: classe hors de votre périmètre")


@dataclass(frozen=True, slots=True)
class BenefitsAsked:
    """The reductions chosen for the children of one enrolment; never two for the same child."""
    large_family: int = 0
    by_staff: Mapping[str, int] = field(default_factory=dict)

    @classmethod
    def of(cls, children: Iterable[Mapping[str, Any]]) -> BenefitsAsked:
        large, staff = 0, Counter()
        for c in children:
            large += bool(c.get("large_family_beneficiary"))
            if not c.get("staff_beneficiary"):
                continue
            if c.get("large_family_beneficiary"):
                raise ValueError("Un même élève ne peut pas cumuler deux réductions financières sans politique explicite")
            if not c.get("staff_member_id"):
                raise ValueError("Choisissez l’agent dont l’enfant est bénéficiaire")
            staff[str(c["staff_member_id"])] += 1
        return cls(large, dict(staff))

    def check_large_family(self, policy: Policy | None, already: int) -> None:
        if not self.large_family:
            return
        if policy is None:
            raise ValueError("La politique Famille nombreuse n'est pas activée")
        limit = int(policy.get("free_beneficiaries") or policy.get("max_beneficiaries") or 0)
        # « Par tranche » (2026-11-06): the limit depends on the size of the family, known once the children are enrolled.
        if not policy.get("per_group") and 0 < limit < already + self.large_family:
            raise ValueError(f"Cette famille ne peut avoir que {limit} bénéficiaire(s) Famille nombreuse pour cette année")

    def check_staff(self, policy: Policy | None, already: Mapping[str, int]) -> None:
        if not self.by_staff:
            return
        if policy is None:
            raise ValueError("La politique Enfants du personnel n'est pas activée")
        limit = int(policy.get("max_beneficiaries") or policy.get("free_beneficiaries") or 0)
        if limit > 0 and any(already.get(agent, 0) + n > limit for agent, n in self.by_staff.items()):
            raise ValueError(f"Cet agent ne peut avoir que {limit} enfant(s) bénéficiaire(s) pour cette année")

    def check_family_size(self, policy: Policy | None, enrolled: int, already: int) -> bool:
        """Is the family large enough this year? A chosen beneficiary without it stops the whole enrolment."""
        if policy is None:
            return False
        minimum = int(policy.get("min_children") or 0)
        eligible = enrolled >= minimum
        if self.large_family and not eligible:
            raise ValueError(f"Bénéficiaire famille nombreuse impossible : le foyer n’atteint pas le seuil de {minimum} enfant(s) inscrits")
        if self.large_family and policy.get("per_group") and minimum > 0:
            per = int(policy.get("free_beneficiaries") or policy.get("max_beneficiaries") or 1)
            allowed = (enrolled // minimum) * per
            if already + self.large_family > allowed:
                raise ValueError(f"Avec {enrolled} enfants inscrits, cette famille peut avoir {allowed} bénéficiaire(s) Famille nombreuse "
                                 f"({per} par tranche de {minimum} enfants) ; {already} déjà accordé(s) cette année")
        return eligible


def benefit_terms(policy: Policy | None) -> dict[str, Any]:
    """What the beneficiary keeps for the year: the rate and every fee the policy covers, frozen (settings parity 2026-10-24)."""
    policy = policy or {}
    return {"configured_percent": policy_percent(policy) if policy else Decimal("0"), "applies_to_fee_code": policy.get("applies_to_fee_code") or "SCOLARITE",
            "applies_to_fee_codes": policy_codes(policy)}


def contact_status(guardian: Mapping[str, Any] | None) -> ContactStatus:
    g = guardian or {}
    return ContactStatus.COMPLETE if g.get("full_name") and (g.get("phone") or g.get("email")) else ContactStatus.TO_COMPLETE


def check_same_family(student: Mapping[str, Any], family_id: Any, refusal: str) -> None:
    if family_id and str(student["family_id"]) != str(family_id):
        raise ValueError(refusal)
