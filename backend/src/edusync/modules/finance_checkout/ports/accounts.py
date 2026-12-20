"""What the cash desk reads about the pupils. Reading only: nothing here writes or locks."""
from __future__ import annotations

from typing import Any, Collection, Mapping, Protocol, Sequence
from uuid import UUID

from edusync.modules.finance_checkout.domain.models import DueCharge


class AccountReader(Protocol):
    def search(self, words: str, limit: int) -> list[dict[str, Any]]: ...

    def children_of(self, family_id: UUID) -> list[dict[str, Any]]: ...

    def pupils_of_the_year(self, limit: int) -> list[dict[str, Any]]: ...

    def charges(self, enrollment_ids: Sequence[UUID]) -> Mapping[UUID, list[tuple[Mapping[str, Any], DueCharge]]]:
        """Every active fee of these pupils, read together: what is shown and what is still payable."""

    def required_at_enrollment(self, enrollment_ids: Sequence[UUID]) -> Mapping[UUID, Collection[UUID]]:
        """The monthly fee each pupil must pay at enrollment, when the school asks for one."""

    def payment_plans(self) -> dict[str, dict[str, Any]]: ...

    def old_debts(self, student_id: UUID) -> list[dict[str, Any]]: ...
