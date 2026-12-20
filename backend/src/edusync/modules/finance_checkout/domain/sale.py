"""Rules of a sale at the cash desk: one article, its price of the moment, never more than the stock."""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from uuid import UUID


@dataclass(frozen=True, slots=True)
class Sale:
    product_id: UUID
    quantity: Decimal
    student_id: UUID | None = None
    enrollment_id: UUID | None = None

    def __post_init__(self):
        if self.quantity <= 0:
            raise ValueError("Quantité invalide")


@dataclass(frozen=True, slots=True)
class Article:
    label: str
    currency: str
    unit_price: Decimal
    in_stock: Decimal | None = None         # None: the school does not follow the stock of this article

    @property
    def stock_tracked(self) -> bool:
        return self.in_stock is not None

    def price_of(self, quantity: Decimal) -> Decimal:
        if self.in_stock is not None and self.in_stock < quantity:
            raise ValueError(f"Stock insuffisant : {self.in_stock} disponible(s)")
        return self.unit_price * quantity
