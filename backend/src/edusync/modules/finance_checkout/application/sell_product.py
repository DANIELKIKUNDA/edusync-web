"""Command « vendre un article »: one receipt, the stock moves with the money, safe to send again."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from edusync.modules.finance_checkout.domain.sale import Sale
from edusync.modules.finance_checkout.ports.sales import SaleLedger


@dataclass(frozen=True, slots=True)
class SellProduct:
    sale: Sale
    idempotency_key: str


@dataclass(slots=True)
class SellProductHandler:
    ledger: SaleLedger

    def __call__(self, command: SellProduct) -> dict[str, Any]:
        sale, key = command.sale, command.idempotency_key
        self.ledger.lock_key(key)
        recorded = self.ledger.recorded(key)
        if recorded:
            if recorded.sale != sale:
                raise ValueError("Idempotency-Key déjà utilisée pour une autre vente")
            return {**recorded.receipt, "replayed": True}
        session_id = self.ledger.open_session()
        article = self.ledger.article_for_update(sale.product_id)
        if not article:
            raise ValueError("Article indisponible")
        total = article.price_of(sale.quantity)
        saved = self.ledger.save(sale, article, total, session_id=session_id, key=key)
        return {**saved, "amount": str(total), "currency": article.currency, "quantity": str(sale.quantity), "product_label": article.label, "replayed": False}
