"""What a sale needs from outside, all in one transaction."""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Mapping, Protocol
from uuid import UUID

from edusync.modules.finance_checkout.domain.sale import Article, Sale


@dataclass(frozen=True, slots=True)
class RecordedSale:
    sale: Sale
    receipt: Mapping[str, str]          # what the cashier saw the first time


class SaleLedger(Protocol):
    def lock_key(self, key: str) -> None: ...

    def recorded(self, key: str) -> RecordedSale | None: ...

    def open_session(self) -> UUID: ...

    def article_for_update(self, product_id: UUID) -> Article | None:
        """The article on sale and its stock, held until the end of the transaction."""

    def save(self, sale: Sale, article: Article, total: Decimal, *, session_id: UUID, key: str) -> Mapping[str, Any]:
        """The payment, the sale and the stock movement; returns id, payment_id and receipt_number."""
