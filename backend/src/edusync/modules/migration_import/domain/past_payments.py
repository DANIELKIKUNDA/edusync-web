"""Payments made before EduSync: they lower what is owed, and never touch the cash desk."""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from edusync.modules.migration_import.domain.batches import ImportRow, stale


@dataclass(frozen=True, slots=True)
class PastPayment:
    """The part of one line that goes to one obligation (a line may be spread over several months)."""
    charge_id: str
    amount: Any


def parts_of(row: ImportRow) -> list[PastPayment]:
    n = row.data
    return [PastPayment(a["charge_id"], a["amount"]) for a in (n.get("allocations") or [{"charge_id": n["charge_id"], "amount": n["amount"]}])]


def still_due(charge: Mapping[str, Any]) -> Decimal:
    return Decimal(str(charge["net_amount"])) - sum((Decimal(str(charge[k])) for k in ("decisions", "paid_amount", "outside_cash")), Decimal("0"))


def check_fits(part: PastPayment, charge: Mapping[str, Any] | None) -> None:
    """Checked again at the last moment: the cash desk may have received money since the analysis."""
    if not charge:
        raise stale()
    if Decimal(str(part.amount)) > still_due(charge):
        raise stale("montant supérieur au reste dû")


def reason_of(n: Mapping[str, Any]) -> str:
    return ("Reprise historique importée — hors caisse" + (f" · {n['notes']}" if n.get("notes") else ""))[:240]
