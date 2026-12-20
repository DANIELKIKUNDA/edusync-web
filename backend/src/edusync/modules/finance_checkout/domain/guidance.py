"""The next gesture proposed to the cashier (Desktop recommended_checkout, suggest_checkout_allocations, fee_bundle_due):
computed from the configured balances only, never an invented amount."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any, Collection, Mapping, Sequence

from edusync.shared.domain.fee_codes import is_tuition_code


@dataclass(frozen=True, slots=True)
class OpenFee:
    id: str
    label: str
    currency: str
    balance: Decimal
    fee_code: str
    due_date: date | None

    def is_future(self, today: date) -> bool:
        return bool(self.due_date and self.due_date > today)


def _line(charge_id: str, amount) -> dict[str, str]:
    return {"charge_id": charge_id, "amount": str(amount)}


def recommend(fees: Sequence[OpenFee], registration: Mapping[str, Any], today: date) -> dict[str, Any]:
    """The fees required at enrollment first, then the oldest one due today; a future fee is named, never proposed."""
    if not fees:
        return {"ready": False, "reason": "Aucun frais impayé", "allocations": [], "total": "0"}
    if registration.get("ready"):
        wanted = [_line(i["charge_id"], i["balance"]) for i in registration["items"] if Decimal(str(i["balance"])) > 0]
        if wanted:
            currencies = {f.id: f.currency for f in fees}
            currency = currencies.get(wanted[0]["charge_id"], "CDF")
            wanted = [w for w in wanted if currencies.get(w["charge_id"], currency) == currency]
            return {"ready": True, "kind": "INSCRIPTION", "label": "Conditions d'inscription", "currency": currency, "allocations": wanted,
                    "total": str(sum(Decimal(w["amount"]) for w in wanted))}
    due = [f for f in fees if not f.is_future(today)]
    if due:
        first = due[0]
        # the whole month: minerval and its linked fees of the same month (frais de pratique, frais connexes), paid together
        month = [f for f in due if f.currency == first.currency and f.due_date == first.due_date and is_tuition_code(f.fee_code)
                 and is_tuition_code(first.fee_code)] or [first]
        return {"ready": True, "kind": "ECHEANCE", "label": first.label, "currency": first.currency,
                "allocations": [_line(f.id, f.balance) for f in month], "total": str(sum((f.balance for f in month), Decimal("0")))}
    later = fees[0]
    return {"ready": False, "reason": "Aucune échéance actuellement exigible. Le prochain frais est futur.",
            "next": {"charge_id": later.id, "label": later.label, "balance": str(later.balance), "currency": later.currency}, "allocations": [], "total": "0"}


def share(fees: Sequence[OpenFee], amount: Decimal, currency: str, today: date, *, include_future: bool = False) -> list[dict[str, str]]:
    """The money given by the parent, put on the oldest fees first."""
    left = Decimal(str(amount)).quantize(Decimal("0.01"))
    if left <= 0:
        return []
    lines = []
    for fee in fees:
        if left <= 0:
            break
        if fee.currency != currency or (fee.is_future(today) and not include_future):
            continue
        part = min(left, fee.balance)
        lines.append({"charge_id": fee.id, "label": fee.label, "amount": str(part)})
        left -= part
    if left > 0:
        raise ValueError("Le montant dépasse les frais sélectionnés ou actuellement exigibles")
    return lines


def wanted_codes(codes: Sequence[str]) -> list[str]:
    return [c.strip().upper() for c in codes if c.strip()]


def bundle(fees: Sequence[OpenFee], codes: Sequence[str], billed: Collection[str], today: date) -> dict[str, Any]:
    """Fees sold together (journal de classe + écusson); ready when the pupil is billed for each of them."""
    items = [f for f in fees if f.fee_code in codes]
    totals: dict[str, str] = {}
    for f in items:
        totals[f.currency] = str(Decimal(totals.get(f.currency, "0")) + f.balance)
    return {"items": [{"id": f.id, "label": f.label, "currency": f.currency, "balance": str(f.balance), "fee_code": f.fee_code,
                       "is_future": f.is_future(today), "due_date": f.due_date} for f in items],
            "totals": totals, "ready": bool(codes) and set(codes) <= set(billed), "fee_codes": list(codes)}
