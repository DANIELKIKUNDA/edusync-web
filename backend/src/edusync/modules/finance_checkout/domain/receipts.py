"""Life of a receipt in the printing queue: À imprimer → Envoyé → Imprimé, or Échec. A paper copy is never invented."""
from __future__ import annotations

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
