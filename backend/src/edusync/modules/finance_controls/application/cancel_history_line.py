"""Annuler UNE ligne de reprise (propriétaire, 01/12/2026, Riziki : l'octobre d'un enfant avait été repris sur son frère).

Rien n'est effacé : une contre-écriture négative annule le règlement hors caisse, la ligne reste visible « annulée »."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any
from uuid import UUID

from edusync.modules.finance_controls.domain.arrangements import NotFound, clear_reason
from edusync.modules.finance_controls.ports.arrangements import ChangeTrail, HistoryLines, PupilScope


@dataclass(slots=True)
class CancelHistoryLineHandler:
    lines: HistoryLines
    scope: PupilScope
    audit: ChangeTrail

    def __call__(self, line_id: UUID, reason: str) -> dict[str, Any]:
        reason, line = clear_reason(reason), self.lines.line(line_id)
        if line is None:
            raise NotFound("Ligne de reprise introuvable")
        self.scope.require_charge(line["charge_id"])
        if self.lines.is_cancelled(line_id):
            raise ValueError("Cette ligne de reprise est déjà annulée")
        settlement = self.lines.settlement(line["regularization_id"])
        if settlement is None:
            raise ValueError("Règlement de reprise introuvable")
        done = {"id": str(self.lines.cancel(line, settlement, reason)), "ledger_id": str(line_id), "charge_id": str(line["charge_id"]), "label": line["label"],
                "amount": str(line["amount"]), "currency": line["currency"], "paid_on": str(line["historical_paid_on"]), "reference": line["historical_reference"],
                "cancelled": True}
        self.audit.change("CANCEL_FINANCE_HISTORY_LINE", "FinanceHistoryLine", line_id, {"cancelled": False, "amount": done["amount"]}, done, reason)
        return done
