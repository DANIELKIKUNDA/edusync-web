"""Command « encaisser, et garder le surplus en fonds anticipé »: one physical tender, all or nothing, safe to send again."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from edusync.modules.finance_checkout.domain.tender import Tender, replayed_split, split_tender
from edusync.modules.finance_checkout.ports.repositories import AdvanceFundDesk, AuditTrail, PaymentDesk, TenderLedger


@dataclass(frozen=True, slots=True)
class CollectWithFund:
    tender: Tender
    idempotency_key: str


@dataclass(slots=True)
class CollectWithFundHandler:
    ledger: TenderLedger
    payments: PaymentDesk
    funds: AdvanceFundDesk
    audit: AuditTrail

    def __call__(self, command: CollectWithFund) -> dict[str, Any]:
        tender, key = command.tender, command.idempotency_key
        payment_key, fund_key = f"{key}:pay", f"{key}:fund"
        self.ledger.lock_key(key)
        recorded = self.ledger.recorded(payment_key=payment_key, fund_key=fund_key)
        split = replayed_split(tender, recorded) if recorded else split_tender(tender, self.ledger.payable_for_update(tender.enrollment_id))
        # collect() still enforces every priority, policy, cash-session and currency rule.
        payment = self.payments.collect(tender, split.payment, payment_key)
        fund = self.funds.receive(tender, split.fund, fund_key)
        if not payment.get("replayed") and not fund.get("replayed"):
            self.audit.record("CHECKOUT_TENDER_WITH_FUND", "FinancePayment", payment["id"],
                              {"payment_amount": str(split.payment), "fund_amount": str(split.fund), "fund_id": str(fund["id"]),
                               "currency": tender.currency})
        return {"payment": payment, "fund": fund, "payment_amount": split.payment, "fund_amount": split.fund,
                "replayed": bool(payment.get("replayed"))}
