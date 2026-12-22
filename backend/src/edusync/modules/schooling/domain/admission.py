"""Enrollment conditions of the school (owner report 2026-11-06).

« On ne peut pas enregistrer un élève inscrit qui n'a pas rempli les conditions fixées par l'école. »

The conditions are the school's AT_ENROLLMENT obligations (settings → Inscriptions: e.g. Inscription + juin). Per child, this
module decides what must be paid now and who is exempted:

* the school's policy (ENROLLMENT document) may exempt the children of staff members and/or the benefit beneficiaries;
* the direction may grant a waiver (« dérogation ») child by child, with a reason (finance.decisions.create);
* a child whose obligations are fully covered by a benefit has nothing to pay anyway (balance 0).
"""
from __future__ import annotations

from decimal import Decimal
from typing import Any, Iterable, Mapping

ZERO = Decimal("0")


class ConditionsNotPaid(ValueError):
    """The enrollment conditions are due and no complete payment was given: nothing is enrolled."""


def money(v: Any) -> Decimal:
    return Decimal(str(v or "0")).quantize(Decimal("0.01"))


def fmt_totals(totals: Mapping[str, Decimal]) -> str:
    def one(cur: str, amount: Decimal) -> str:
        s = f"{amount:,.2f}".replace(",", " ").replace(".", ",")
        return f"{s[:-3] if s.endswith(',00') else s} {'FC' if cur == 'CDF' else '$'}"
    return " + ".join(one(c, a) for c, a in sorted(totals.items()) if a > 0)


def totals_of(items: Iterable[Mapping[str, Any]]) -> dict[str, Decimal]:
    out: dict[str, Decimal] = {}
    for i in items:
        out[i["currency"]] = out.get(i["currency"], ZERO) + money(i["amount"])
    return out


def exemption_of(child: Mapping[str, Any], policy: Mapping[str, Any], waiver: Mapping[str, Any] | None) -> dict[str, Any] | None:
    if waiver is not None:
        return {"kind": "WAIVER", "label": "Dérogation de la direction", "reason": waiver.get("reason")}
    if policy.get("conditions_exempt_benefit_beneficiaries") and (child.get("large_family_beneficiary") or child.get("staff_beneficiary")):
        return {"kind": "BENEFIT", "label": "Bénéficiaire d’un avantage (exempté par la politique de l’école)"}
    if policy.get("conditions_exempt_staff_children") and child.get("staff_member_id"):
        return {"kind": "STAFF_CHILD", "label": "Enfant du personnel (exempté par la politique de l’école)"}
    return None


def child_conditions(index: int, enrollment_id: Any, pupil: Mapping[str, Any] | None, due: Mapping[str, Any], exemption: dict[str, Any] | None) -> dict[str, Any]:
    """Obligations required at enrollment, still unpaid, and the exemption that applies (if any)."""
    items = [{"charge_id": i["charge_id"], "label": i["label"], "currency": i["currency"], "amount": str(money(i["balance"]))}
             for i in due.get("items", []) if money(i["balance"]) > 0]
    # A condition this class should carry but no fee of the class bills (e.g. June not configured for 4ème HP):
    # the child is NOT free — the enrollment is refused until the fees are configured or the direction waives it.
    missing = [m["label"] for m in due.get("missing", [])]
    return {"index": index, "enrollment_id": str(enrollment_id), "student_id": str(pupil["student_id"]) if pupil else None,
            "name": pupil["name"] if pupil else "", "class_label": pupil["class_label"] if pupil else "",
            "items": items, "totals": {k: str(v) for k, v in totals_of(items).items()},
            "exemption": exemption, "to_pay": exemption is None and bool(items),
            "missing": missing, "blocked": exemption is None and bool(missing),
            "configured": bool(due.get("bundle")), "complete": bool(due.get("ready"))}


def family_conditions(children: list[dict[str, Any]]) -> dict[str, Any]:
    totals = totals_of(i for c in children if c["to_pay"] for i in c["items"])
    blocked = [c for c in children if c["blocked"]]
    return {"children": children, "totals": {k: str(v) for k, v in totals.items() if v > 0},
            "requires_payment": any(v > 0 for v in totals.values()), "blocked": bool(blocked),
            "blocked_message": blocked_message(blocked) if blocked else None}


def blocked_message(blocked: list[dict[str, Any]]) -> str:
    """French, child by child: which required fee is not configured for which class, and what to do."""
    def one(c: dict[str, Any]) -> str:
        return f"{' et '.join(dict.fromkeys(c['missing']))} pour {c['name'] or 'l’enfant'} ({c['class_label'] or 'classe'})"
    return ("Conditions d’inscription non configurées : " + " ; ".join(one(c) for c in blocked)
            + ". Aucun enfant n’a été inscrit : configurez ces frais pour la classe (Finances → Frais) ou accordez une dérogation.")


def basket_lines(due: Mapping[str, Any]) -> list[dict[str, Any]]:
    """One family-basket line per child and currency: exactly the unpaid enrollment obligations (no more, no less)."""
    lines = []
    for c in due["children"]:
        if c["to_pay"]:
            for cur, amount in sorted(totals_of(c["items"]).items()):
                lines.append({"enrollment_id": c["enrollment_id"], "charge_ids": [i["charge_id"] for i in c["items"] if i["currency"] == cur],
                              "amount": str(amount), "currency": cur})
    return lines


def covers(basket: Mapping[str, Any], totals: Mapping[str, Decimal]) -> bool:
    paid = totals_of(basket.get("lines", []))
    return all(paid.get(c, ZERO) >= a for c, a in totals.items())
