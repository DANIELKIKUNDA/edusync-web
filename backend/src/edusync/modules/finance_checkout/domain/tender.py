"""One tender handed over by the parent, worth more than the selected fees: the fees are paid, the rest becomes a separate
advance fund. Two ledger lines, two receipts, never an anticipation plan."""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Iterable
from uuid import UUID


@dataclass(frozen=True, slots=True)
class PayableCharge:
    id: UUID
    currency: str
    remaining: Decimal


@dataclass(frozen=True, slots=True)
class Tender:
    """What the cashier typed."""
    enrollment_id: UUID
    charge_ids: tuple[UUID, ...]
    amount: Decimal
    currency: str
    mode: str = "CASH"
    reference: str | None = None


@dataclass(frozen=True, slots=True)
class RecordedLine:
    enrollment_id: UUID
    amount: Decimal
    currency: str
    mode: str
    reference: str | None


@dataclass(frozen=True, slots=True)
class RecordedTender:
    """What the ledger already holds under the same key. No fund = the key served an ordinary payment."""
    payment: RecordedLine
    charge_ids: frozenset[UUID]
    fund: RecordedLine | None


@dataclass(frozen=True, slots=True)
class TenderSplit:
    payment: Decimal
    fund: Decimal


def replayed_split(tender: Tender, recorded: RecordedTender) -> TenderSplit:
    """The same key gives back the same split, or is refused: it never changes a recorded tender."""
    fund = recorded.fund
    reference = (tender.reference or "").strip()

    def same(line: RecordedLine) -> bool:
        return (line.enrollment_id == tender.enrollment_id and line.currency == tender.currency and line.mode == tender.mode
                and (line.reference or "") == reference)

    if (fund is None or recorded.charge_ids != set(tender.charge_ids) or not same(recorded.payment) or not same(fund)
            or recorded.payment.amount + fund.amount != tender.amount):
        raise ValueError("Idempotency-Key déjà utilisée pour un autre montant ou contexte")
    return TenderSplit(recorded.payment.amount, fund.amount)


def split_tender(tender: Tender, payable: Iterable[PayableCharge]) -> TenderSplit:
    """The selected fees are settled in full; only what exceeds them goes to the fund."""
    by_id = {c.id: c for c in payable}
    selected = tender.charge_ids
    if len(set(selected)) != len(selected) or any(i not in by_id for i in selected):
        raise ValueError("Sélection des frais invalide ou déjà soldée")
    if any(by_id[i].currency != tender.currency for i in selected):
        raise ValueError("Les frais sélectionnés doivent avoir une seule devise")
    payment = sum((by_id[i].remaining for i in selected), Decimal("0"))
    fund = tender.amount - payment
    if payment <= 0 or fund <= 0:
        raise ValueError("Aucun excédent : utilisez l’encaissement normal")
    return TenderSplit(payment, fund)
