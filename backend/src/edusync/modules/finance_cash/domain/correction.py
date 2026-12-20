"""Correcting a payment: a counter-operation, or the same money given to the right pupil. A payment is never changed nor deleted.

A cashier corrects only his own payment while his session is open; anything else needs the superior authority."""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Collection, Mapping, Sequence
from uuid import UUID

STATUS = {"ANNULATION": "ANNULE", "REMBOURSEMENT": "REMBOURSE"}


class NotFound(LookupError):
    pass


class SupervisorRequired(PermissionError):
    pass


@dataclass(frozen=True, slots=True)
class Corrector:
    user_id: UUID
    membership_id: UUID
    can_own: bool
    can_supervisor: bool


@dataclass(frozen=True, slots=True)
class Due:
    """One fee of the right pupil."""
    charge_id: UUID
    currency: str
    remaining: Decimal


def reversal_reason(kind: str, reason: str) -> str:
    if kind not in STATUS:
        raise ValueError("Type de contre-opération invalide")
    reason = (reason or "").strip()
    if len(reason) < 3:
        raise ValueError("Le motif est obligatoire et doit être explicite")
    return reason


def reassignment_reason(reason: str) -> str:
    reason = (reason or "").strip()
    if len(reason) < 5:
        raise ValueError("Le motif est obligatoire : écrivez ce qui s'est passé")
    return reason


def reversal_authority(payment: Mapping[str, Any], who: Corrector) -> str:
    own = (str(payment["actor_user_id"]) == str(who.user_id) and str(payment["session_membership"]) == str(who.membership_id)
           and payment["session_status"] == "OPEN")
    if own and who.can_own:
        return "OWN"
    if who.can_supervisor:
        return "SUPERVISOR"
    raise SupervisorRequired("Paiement d'un autre caissier ou caisse déjà clôturée : la contre-opération relève de l'autorité supérieure")


def reassignment_authority(payment: Mapping[str, Any], who: Corrector) -> str:
    if str(payment["actor_user_id"]) == str(who.user_id):
        return "OWN"
    if not who.can_supervisor:
        raise SupervisorRequired("Ce paiement a été encaissé par une autre personne : la correction revient au gestionnaire")
    return "SUPERVISOR"


def spread(amount: Decimal, currency: str, dues: Sequence[Due], chosen: Collection[UUID]) -> list[tuple[UUID, Decimal]]:
    """The whole payment on the chosen fees, oldest first; never more than what the pupil owes."""
    if not dues or len(dues) != len(set(map(str, chosen))):
        raise ValueError("Choisissez les frais de l'élève que ce paiement règle")
    if any(d.currency != currency for d in dues):
        raise ValueError("Les frais choisis ne sont pas dans la monnaie du paiement")
    left, plan = amount, []
    for due in dues:
        part = min(max(due.remaining, Decimal("0")), left)
        if part > 0:
            plan.append((due.charge_id, part))
            left -= part
    if left > 0:
        raise ValueError("Le paiement dépasse ce que cet élève doit pour les frais choisis : ajoutez un frais ou choisissez un autre élève")
    return plan
