"""Rules of the family basket: several explicit lines, all or none. EduSync never spreads one family amount across children."""
from __future__ import annotations

import hashlib
import json
from collections import Counter
from dataclasses import dataclass
from decimal import Decimal
from typing import Iterable, Mapping
from uuid import UUID

from edusync.modules.finance_checkout.domain.payment import Payment

MAX_LINES = 20


@dataclass(frozen=True, slots=True)
class FamilyBasket:
    family_id: UUID
    lines: tuple[Payment, ...]          # one ordinary payment, with its own receipt, per child and currency
    mode: str = "CASH"
    reference: str | None = None

    @property
    def enrollment_ids(self) -> set[UUID]:
        return {line.enrollment_id for line in self.lines}

    @property
    def fingerprint(self) -> str:
        """Stored with the basket and compared when the same key comes back: its writing must never change, or baskets already
        recorded would be refused when sent again. CASH without reference keeps the writing of the first baskets."""
        request = {"family_id": str(self.family_id),
                   "lines": [{"enrollment_id": str(x.enrollment_id), "charge_ids": sorted(str(c) for c in x.charge_ids),
                              "amount": str(x.amount.normalize()), "currency": x.currency} for x in self.lines]}
        if self.mode != "CASH" or self.reference:
            request.update(mode=self.mode, reference=self.reference)
        return hashlib.sha256(json.dumps(request, sort_keys=True).encode()).hexdigest()

    def require_valid(self) -> None:
        if not 1 <= len(self.lines) <= MAX_LINES:
            raise ValueError("Un panier contient de 1 à 20 lignes")
        if max(Counter((x.enrollment_id, x.currency) for x in self.lines).values()) > 1:
            raise ValueError("Une seule ligne par élève et par devise : regroupez les frais")

    def require_family(self, pupils_of_family: Iterable[UUID]) -> None:
        if self.enrollment_ids - set(pupils_of_family):
            raise ValueError("Un élève du panier n’appartient pas à cette famille")

    def totals(self) -> Mapping[str, Decimal]:
        """CDF and USD stay apart."""
        out: dict[str, Decimal] = {}
        for line in self.lines:
            out[line.currency] = out.get(line.currency, Decimal("0")) + line.amount
        return out
