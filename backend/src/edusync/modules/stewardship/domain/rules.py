"""Rules of the school's stewardship (stock, assets, counts). Pure: no database, no HTTP; each refusal is a RuleViolation."""
from __future__ import annotations

from decimal import Decimal

from edusync.shared.domain.errors import RuleViolation

# ---- stock ---------------------------------------------------------------------------------------------------------

def movement_delta(movement_type: str, quantity: Decimal, direction: str | None) -> Decimal:
    """A receipt adds, an issue removes, an adjustment goes the way it says (and must say it)."""
    if movement_type == "ADJUSTMENT" and direction is None:
        raise RuleViolation("Précisez le sens de la correction de stock", 422)
    if movement_type == "RECEIPT":
        return quantity
    if movement_type == "ISSUE":
        return -quantity
    return quantity if direction == "INCREASE" else -quantity


def stock_after(current, delta: Decimal, *, message: str = "Stock insuffisant") -> Decimal:
    """The stock never goes below zero."""
    after = Decimal(str(current)) + delta
    if after < 0:
        raise RuleViolation(message)
    return after


def same_version(current, expected, message: str) -> None:
    """Someone else changed it in between: reload before changing it."""
    if expected is not None and str(expected).strip('"') != str(current):
        raise RuleViolation(message)

# ---- assets --------------------------------------------------------------------------------------------------------

def editable_asset(status: str, message: str = "Un bien sorti du patrimoine ne peut plus être modifié") -> None:
    """An asset taken out of the inventory (DISPOSED) is frozen."""
    if status == "DISPOSED":
        raise RuleViolation(message)


def edit_changes_nothing(old: dict, *, tag, notes, quantity) -> bool:
    return old["asset_tag"] == tag and old["notes"] == notes and old["quantity"] == quantity


def status_change_changes_nothing(old: dict, *, status: str, location_id) -> bool:
    return status == old["status"] and (location_id is None or location_id == old["location_id"])


def repair_target(status: str, *, completed: bool) -> str:
    """Opening a repair puts the asset IN_REPAIR; closing one gives it back GOOD."""
    if status in ("LOST", "DISPOSED"):
        raise RuleViolation("Réparation impossible pour un bien perdu ou sorti du patrimoine")
    if not completed and status not in ("GOOD", "TO_REPAIR", "IN_REPAIR", "OUT_OF_SERVICE"):
        raise RuleViolation("État incompatible avec une réparation")
    if completed and status not in ("IN_REPAIR", "TO_REPAIR"):
        raise RuleViolation("Aucune réparation en cours à clôturer")
    return "GOOD" if completed else "IN_REPAIR"

# ---- counts --------------------------------------------------------------------------------------------------------

def open_count(state: str, message: str = "Inventaire validé : il ne peut plus être modifié") -> None:
    """A validated count is immutable."""
    if state != "DRAFT":
        raise RuleViolation(message)


def justified_variance(counted, theoretical, reason: str | None) -> Decimal:
    """Every gap between what was counted and what the books say is explained."""
    delta = Decimal(str(counted)) - Decimal(str(theoretical))
    if delta and not (reason or "").strip():
        raise RuleViolation("Justification requise pour chaque écart", 422)
    return delta


def something_counted(lines) -> None:
    if not lines:
        raise RuleViolation("Aucun comptage à valider", 422)
