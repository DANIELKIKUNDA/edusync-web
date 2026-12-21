"""Command « enregistrer une dépense »."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from edusync.modules.finance_cash.domain.expense import Expense
from edusync.modules.finance_cash.ports.operations import ChangeTrail, ExpenseLedger


@dataclass(slots=True)
class RecordExpenseHandler:
    ledger: ExpenseLedger
    audit: ChangeTrail

    def __call__(self, expense: Expense) -> dict[str, Any]:
        label = self.ledger.fee_label(expense.fee_type_id) if expense.fee_type_id else None
        if expense.fee_type_id and label is None:
            raise ValueError("Type de frais introuvable pour cette école")
        session = self.ledger.open_session()
        if not session:
            raise ValueError("Aucune caisse ouverte pour cet utilisateur")
        self.ledger.require_school_day_open(session["business_date"])
        self.ledger.require_session_of_today(session["business_date"])
        saved = {"id": str(self.ledger.save_expense(session["id"], expense)), "cash_session_id": str(session["id"]), "category": expense.category,
                 "amount": str(expense.amount), "currency": expense.currency, "reason": expense.reason, "reference": expense.reference,
                 "fee_type_id": str(expense.fee_type_id) if expense.fee_type_id else None, "fee_label": label}
        self.audit.change("RECORD_EXPENSE", "CashExpense", saved["id"], None, saved)
        return saved
