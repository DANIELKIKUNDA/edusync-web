"""What is read to advise the cashier."""
from __future__ import annotations

from typing import Any, Collection, Mapping, Protocol, Sequence
from uuid import UUID

from edusync.modules.finance_checkout.domain.guidance import OpenFee


class GuidanceReader(Protocol):
    def open_fees(self, enrollment_id: UUID) -> list[OpenFee]:
        """The fees still owed by the pupil, oldest first."""

    def registration(self, enrollment_id: UUID) -> Mapping[str, Any]: ...

    def billed_codes(self, enrollment_id: UUID, codes: Sequence[str]) -> Collection[str]: ...
