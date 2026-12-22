"""Benefits of a pupil: « Famille nombreuse » and « Enfant d'agent », as the school set them for the year."""
from __future__ import annotations

from decimal import Decimal
from typing import Any, Iterable, Mapping

from edusync.shared.domain.fee_codes import same_fee

KINDS = {"LARGE_FAMILY": "Famille nombreuse", "STAFF_CHILD": "Enfant d'agent"}
DEFAULT_FEE = "SCOLARITE"


def policy_percent(policy: Mapping[str, Any]) -> Decimal:
    return Decimal("100") if int(policy.get("free_beneficiaries") or 0) > 0 else Decimal(str(policy.get("discount_percent") or 0))


def policy_codes(policy: Mapping[str, Any]) -> tuple[str, ...]:
    return tuple(c for c in (policy.get("applies_to_fee_codes") or []) if c)


def covered(fee_code: str, codes: Iterable[str], fallback: str | None) -> bool:
    """No code at all means every fee."""
    wanted = list(codes) or ([fallback] if fallback else [])
    return not wanted or any(same_fee(c, fee_code) for c in wanted)


def require_can_receive(kind: str, student_status: str, already: Iterable[str]) -> None:
    already = list(already)
    if student_status != "ACTIVE":
        raise ValueError("Cet élève n'est plus actif : aucun avantage ne peut lui être attribué")
    if kind in already:
        raise ValueError(f"Cet élève est déjà bénéficiaire « {KINDS[kind]} » cette année")
    if already:
        raise ValueError("Un même élève ne peut pas cumuler deux avantages : retirez d'abord l'autre")


def require_large_family(policy: Mapping[str, Any], enrolled: int, beneficiaries: int) -> None:
    minimum = int(policy.get("min_children") or 0)
    if enrolled < minimum:
        raise ValueError(f"Famille nombreuse impossible : le foyer a {enrolled} enfant(s) inscrit(s), le seuil est de {minimum}. "
                         "Regroupez d'abord les frères et sœurs dans une même famille.")
    # Même règle qu'à l'inscription : la limite ne s'applique que « par tranche » (per_group).
    per = int(policy.get("free_beneficiaries") or policy.get("max_beneficiaries") or 1)
    allowed = (enrolled // minimum) * per if policy.get("per_group") and minimum > 0 else 0
    if allowed > 0 and beneficiaries + 1 > allowed:
        raise ValueError(f"Avec {enrolled} enfants inscrits, cette famille peut avoir {allowed} bénéficiaire(s) Famille nombreuse ; "
                         f"{beneficiaries} déjà accordé(s) cette année")


def require_staff_child(policy: Mapping[str, Any], beneficiaries: int) -> None:
    limit = int(policy.get("max_beneficiaries") or policy.get("free_beneficiaries") or 0)
    if limit > 0 and beneficiaries + 1 > limit:
        raise ValueError(f"Cet agent ne peut avoir que {limit} enfant(s) bénéficiaire(s) pour cette année")


def policy_for_the_form(policy: Mapping[str, Any] | None, fee_types: list[tuple[str, str]]) -> dict[str, Any] | None:
    if not policy:
        return None
    free, most = int(policy.get("free_beneficiaries") or 0), int(policy.get("max_beneficiaries") or 0)
    # Desktop: large family limit = free or max beneficiaries; staff child limit = max or free beneficiaries.
    limit = (free or most) if policy["benefit_type"] == "LARGE_FAMILY" else (most or free)
    codes = [c for c in (policy.get("applies_to_fee_codes") or [policy.get("applies_to_fee_code")]) if c]

    def label(code: str) -> str:
        return next((l for c, l in fee_types if c == code), None) or next((l for c, l in fee_types if same_fee(code, c)), code)
    return {"min_children": int(policy.get("min_children") or 0), "beneficiary_limit": limit, "per_group": bool(policy.get("per_group")),
            "discount_percent": "100" if free > 0 else str(policy.get("discount_percent") or 0), "fee_code": policy.get("applies_to_fee_code") or DEFAULT_FEE,
            "fee_codes": codes or [DEFAULT_FEE],
            # Words for the screen: the school's own fee labels; no code at all means every fee.
            "fee_labels": list(dict.fromkeys(label(c) for c in codes)), "all_fees": not codes}


def why_not_offered(year_label: str, other: Mapping[str, Any] | None) -> str | None:
    """Owner report 2026-11-08: when the choice is not offered, the form says why (never a silent absence)."""
    if other and other["this_year"]:
        return f"La politique « Famille nombreuse » est désactivée pour {year_label} (Paramètres → Avantages)."
    if other and other["enabled"]:
        return f"La politique « Famille nombreuse » est réglée pour {other['label']}, pas pour l’année en cours {year_label} (Paramètres → Avantages)."
    return None
