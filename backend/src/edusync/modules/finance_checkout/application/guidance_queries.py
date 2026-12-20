"""Queries « que proposer au caissier ? » (read side)."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any, Sequence
from uuid import UUID

from edusync.modules.finance_checkout.domain import guidance
from edusync.modules.finance_checkout.ports.guidance import GuidanceReader


@dataclass(slots=True)
class CheckoutGuidance:
    reader: GuidanceReader
    today: date

    def recommended(self, enrollment_id: UUID) -> dict[str, Any]:
        return guidance.recommend(self.reader.open_fees(enrollment_id), self.reader.registration(enrollment_id), self.today)

    def suggest(self, enrollment_id: UUID, amount: Decimal, currency: str, *, include_future: bool = False) -> list[dict[str, str]]:
        return guidance.share(self.reader.open_fees(enrollment_id), amount, currency, self.today, include_future=include_future)

    def fee_bundle(self, enrollment_id: UUID, codes: Sequence[str]) -> dict[str, Any]:
        codes = guidance.wanted_codes(codes)
        return guidance.bundle(self.reader.open_fees(enrollment_id), codes, self.reader.billed_codes(enrollment_id, codes), self.today)
