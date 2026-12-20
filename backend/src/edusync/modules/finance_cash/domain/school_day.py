"""The school's cash day: its totals per currency, and when it may be closed or reopened."""
from __future__ import annotations

from decimal import Decimal
from typing import Any, Iterable, Mapping

from edusync.modules.finance_cash.domain.money import money

SOURCE_LABELS = {"PAIEMENT_ELEVE": "Paiement élève", "VENTE_ARTICLE": "Vente article", "DEPENSE_JOURNALIERE": "Dépense",
                 "ANNULATION": "Annulation", "REMBOURSEMENT": "Remboursement", "FONDS_ANTICIPE": "Fonds anticipé",
                 "RESTITUTION_FONDS_ANTICIPE": "Restitution fonds anticipé"}


def add_operations(operations: Iterable[Mapping[str, Any]]) -> tuple[list[dict[str, str]], list[dict[str, str]]]:
    """(totals per currency, detail per source, direction and currency)."""
    buckets: dict[str, dict[str, Decimal]] = {}
    detail: dict[tuple[str, str, str], Decimal] = {}
    for op in operations:
        amount, key = money(op["amount"]), (op["source"], op["direction"], op["currency"])
        buckets.setdefault(op["currency"], {"entries": Decimal("0"), "outflows": Decimal("0")})["entries" if op["direction"] == "ENTREE" else "outflows"] += amount
        detail[key] = detail.get(key, Decimal("0")) + amount
    totals = [{"currency": c, "entries": str(v["entries"]), "outflows": str(v["outflows"]), "net": str(v["entries"] - v["outflows"])} for c, v in sorted(buckets.items())]
    return totals, [{"source": s, "label": SOURCE_LABELS.get(s, s), "direction": d, "currency": c, "amount": str(a)} for (s, d, c), a in sorted(detail.items())]


def is_closed(day: Mapping[str, Any] | None) -> bool:
    return bool(day and day["status"] == "CLOSED")


def refuse_open_sessions(count: int) -> None:
    if count:
        raise ValueError(f"Clôturez d'abord les caisses individuelles encore ouvertes ({count}) avant la clôture de la journée de l'école")


def reopening_reason(reason: str) -> str:
    reason = (reason or "").strip()
    if len(reason) < 5:
        raise ValueError("Un motif explicite est obligatoire pour rouvrir la caisse")
    return reason
