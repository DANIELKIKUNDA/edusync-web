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


def total_by_currency(operations: Iterable[Mapping[str, Any]]) -> dict[Any, Decimal]:
    """FC and USD are never added together."""
    out: dict[Any, Decimal] = {}
    for op in operations:
        out[op.get("currency")] = out.get(op.get("currency"), Decimal("0")) + Decimal(str(op.get("amount") or 0))
    return out


def fee_tables(rows: Iterable[Mapping[str, Any]]) -> list[tuple[str, list[Mapping[str, Any]], tuple[Decimal, ...]]]:
    """Per currency: its fees, then (entries, outflows, balance) of all of them."""
    rows = list(rows)
    out = []
    for currency in sorted({r["currency"] for r in rows}):
        lines = [r for r in rows if r["currency"] == currency]
        out.append((currency, lines, tuple(sum((Decimal(str(r[k])) for r in lines), Decimal(0)) for k in ("entries", "outflows", "balance"))))
    return out


def cashiers_of(operations: Iterable[Mapping[str, Any]]) -> list[str]:
    return sorted({str(op.get("user_name")) for op in operations if op.get("user_name")})
