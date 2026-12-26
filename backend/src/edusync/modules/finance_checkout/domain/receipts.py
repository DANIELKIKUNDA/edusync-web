"""Life of a receipt in the printing queue: À imprimer → Envoyé → Imprimé, or Échec. A paper copy is never invented."""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any

PENDING, SUBMITTED, PRINTED, FAILED = STATES = ("PENDING", "SUBMITTED", "PRINTED", "FAILED")


class ReceiptNotFound(LookupError):
    """Unknown receipt, or a receipt this person may not see: the answer is the same."""


class AlreadyPrinted(ValueError):
    pass


def must_write(current: str, wanted: str) -> bool:
    """False when the queue already says it (a second confirmation records no second copy)."""
    if current == PRINTED:
        if wanted in (PRINTED, SUBMITTED):
            return False
        raise AlreadyPrinted("Reçu déjà confirmé imprimé")
    return not (current == wanted == SUBMITTED)


def collector_title(civility: str | None) -> str:
    return {"M": "CAISSIER", "MME": "CAISSIÈRE"}.get(civility, "ENCAISSEMENT EFFECTUÉ PAR")


def paid_period(item: Mapping[str, Any], academic_year: Any) -> tuple[str, str]:
    """(what was paid for, the month or the year beside it)"""
    label = str(item.get("period_label") or "")
    value = str(item.get("period_value") or "")
    if item.get("periodicity") == "INSTALLMENT":
        number = item.get("sequence_order")
        if number:
            label = f"{number}{'re' if number == 1 else 'e'} tranche"
        return (f"Paiement de la {label}" if label else "Paiement par tranche"), ""
    if item.get("periodicity") == "MONTHLY" and label and len(value) == 7 and value[2] == "/":
        return f"{label} {value[3:]}", ""
    return label, value or str(academic_year or "")
