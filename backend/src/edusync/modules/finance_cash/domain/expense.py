"""An expense paid from the cashier's drawer (Desktop record_expense)."""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from uuid import UUID

from edusync.modules.finance_cash.domain.money import money
from edusync.modules.finance_cash.domain.session import CURRENCIES


@dataclass(frozen=True, slots=True)
class Expense:
    category: str
    amount: Decimal
    currency: str
    reason: str
    reference: str | None = None
    fee_type_id: UUID | None = None         # « pris dans les frais de l'État » (owner, 2026-11-22)

    @classmethod
    def of(cls, category: str, amount: Decimal, currency: str, reason: str, reference: str | None = None, fee_type_id: UUID | None = None) -> Expense:
        expense = cls((category or "").strip(), money(amount), currency, (reason or "").strip(), (reference or "").strip() or None, fee_type_id)
        if not expense.category or len(expense.reason) < 3:
            raise ValueError("Catégorie et motif de dépense obligatoires")
        if expense.amount <= 0 or currency not in CURRENCIES:
            raise ValueError("Montant ou devise invalide")
        return expense
