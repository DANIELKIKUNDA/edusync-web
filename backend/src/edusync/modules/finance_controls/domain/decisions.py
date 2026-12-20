"""Financial decisions of one enrollment (Desktop app/db/financial_decisions.py): what may be decided, and what it takes off each fee.

In priority order, each matching decision reduces what is left of the fee (PERCENT of it, FIXED capped by it). A non-cumulative
decision stops the non-cumulative ones after it. A FIXED decision only touches fees of its own currency: CDF and USD are never
converted. The net of the fee itself is never rewritten."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import Any, Iterable, Mapping
from uuid import UUID

CENT = Decimal("0.01")
SCOPES = {"ALL_FEES", "FEE_CODE", "FEE_CATEGORY", "CHARGE"}
KINDS = {"DISCOUNT", "EXEMPTION", "INDIVIDUAL_FREE", "COLLECTIVE_EXEMPTION", "DIRECTION_EXCEPTION", "THIRD_PARTY_COVERAGE"}
FULL = {"EXEMPTION", "INDIVIDUAL_FREE", "COLLECTIVE_EXEMPTION"}
SETTLERS = {"FAMILY_CASH", "PAYROLL_DEDUCTION", "THIRD_PARTY"}            # who settles one fee
PAYERS = {"FAMILY", "PAYROLL", "SCHOOL", "THIRD_PARTY"}                   # who answers for the enrollment
FOREIGN_CHARGE = "Ce frais n'appartient pas à cette inscription"


class Invalid(ValueError):
    """What was sent cannot be read as a request."""


def money(value: Any) -> Decimal:
    return Decimal(str(value or 0)).quantize(CENT, rounding=ROUND_HALF_UP)


def _clean(value: str | None) -> str:
    return (value or "").strip()


@dataclass(frozen=True, slots=True)
class DecisionRule:
    kind: str
    scope_type: str
    target: str | None
    value_type: str
    value: Decimal
    currency: str
    reason: str
    reference: str | None = None
    priority: int = 100
    cumulative: bool = True
    period_start: date | None = None
    period_end: date | None = None
    effective_from: date | None = None
    effective_to: date | None = None

    @classmethod
    def of(cls, *, kind: str, scope_type: str, target: str | None, value_type: str, value: Decimal, currency: str, reason: str, reference: str | None = None,
           **rest: Any) -> DecisionRule:
        scope_type, kind, value_type, target = _clean(scope_type).upper(), _clean(kind).upper(), _clean(value_type).upper(), _clean(target) or None
        if scope_type not in SCOPES or kind not in KINDS:
            raise ValueError("Portée ou nature de décision financière invalide")
        if value_type not in ("PERCENT", "FIXED"):
            raise ValueError("La valeur doit être un pourcentage ou un montant fixe")
        amount = money(value)
        if amount < 0 or (value_type == "PERCENT" and amount > 100):
            raise ValueError("Valeur de décision financière invalide")
        if kind in FULL:
            value_type, amount = "PERCENT", Decimal("100.00")
        if not _clean(reason):
            raise ValueError("Le motif de la décision financière est obligatoire")
        if currency not in ("CDF", "USD"):
            raise ValueError("Devise invalide")
        if scope_type != "ALL_FEES" and not target:
            raise ValueError("La cible de la décision financière est obligatoire")
        if scope_type == "FEE_CODE":
            target = target.upper()
        if scope_type == "CHARGE":
            try:
                target = str(UUID(target))
            except ValueError:
                raise ValueError(FOREIGN_CHARGE) from None
        return cls(kind, scope_type, target, value_type, amount, currency, _clean(reason), _clean(reference) or None, **rest)


def matches(decision: Mapping[str, Any], charge: Mapping[str, Any]) -> bool:
    scope = decision["scope_type"]
    if scope == "CHARGE":
        return str(decision.get("charge_id") or decision.get("scope_ref")) == str(charge["id"])
    if scope in ("FEE_CODE", "FEE_CATEGORY"):
        return (decision.get("scope_ref") or "").upper() == charge["fee_code" if scope == "FEE_CODE" else "fee_category"]
    return True


def _covers(decision: Mapping[str, Any], due: date | None) -> bool:
    if not due:
        return True
    start, end, since, until = (decision.get(k) for k in ("period_start", "period_end", "effective_date", "effective_to"))
    return not ((start and due < start) or (end and due > end) or (since and decision.get("model") == "DESKTOP" and due < since) or (until and due > until))


@dataclass(frozen=True, slots=True)
class Reduction:
    decision_id: Any
    amount: Decimal
    net_after: Decimal


def reductions(charge: Mapping[str, Any], decisions: Iterable[Mapping[str, Any]]) -> list[Reduction]:
    """What each decision, given in priority order, takes off this fee."""
    current, non_cumulative_applied, out = money(charge["net_amount"]), False, []
    for d in decisions:
        if not matches(d, charge) or not _covers(d, charge["due_date"]):
            continue
        if non_cumulative_applied and not d["cumulative"]:
            continue
        if d["value_type"] == "PERCENT":
            taken = money(current * money(d["value_amount"]) / Decimal(100))
        elif d["currency"] != charge["currency"]:
            continue
        else:
            taken = money(min(current, money(d["value_amount"] if d["value_amount"] is not None else d["amount"])))
        if taken <= 0:
            continue
        current = money(max(Decimal("0"), current - taken))
        out.append(Reduction(d["id"], taken, current))
        non_cumulative_applied = non_cumulative_applied or not d["cumulative"]
    return out


def position(charge: Mapping[str, Any], applied: Iterable[Mapping[str, Any]], outside: Any) -> dict[str, str]:
    """One fee explained: gross, benefit, what was decided, what is settled (cash desk and outside), what remains."""
    net, settled = money(charge["net_amount"]), money(charge["paid_amount"]) + money(outside)
    decided = sum((money(a["applied_amount"]) for a in applied), Decimal("0"))
    return {"gross": str(money(charge.get("gross_amount") or charge["net_amount"])), "benefit_discount": str(money(charge.get("discount_amount"))),
            "net_before_decisions": str(net), "decisions_total": str(decided), "net_after_decisions": str(max(Decimal("0"), net - decided)),
            "settled": str(settled), "remaining": str(max(Decimal("0"), net - decided - settled))}


def settlement_status(found: Mapping[str, str], neutralised: bool) -> str:
    return ("NEUTRALISEE" if neutralised else "EXONEREE" if money(found["net_after_decisions"]) <= 0 else "SOLDEE" if money(found["remaining"]) <= 0
            else "PARTIELLE" if money(found["settled"]) > 0 else "A_REGLER")


def check_planned_settlement(settler: str, amount: Decimal, reason: str) -> None:
    if settler not in SETTLERS:
        raise ValueError("Responsabilité de règlement invalide")
    if amount <= 0 or not reason:
        raise ValueError("Charge, montant et motif sont obligatoires")


def check_payer(payer: str, start: date, until: date | None) -> None:
    if payer not in PAYERS:
        raise Invalid("Responsabilité invalide")
    if until and until < start:
        raise Invalid("Période invalide")
