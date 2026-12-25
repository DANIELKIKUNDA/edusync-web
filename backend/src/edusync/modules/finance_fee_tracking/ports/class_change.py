"""What the change of class needs from the fees."""
from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Protocol

from edusync.modules.finance_fee_tracking.domain.class_change import Owed, Price


class ClassChangeFees(Protocol):
    def owed(self) -> list[Owed]:
        """Every fee of the enrollment, locked, stopped ones included."""

    def prices(self) -> list[Price]:
        """The active schedule of the class the pupil is in now, without the months the school does not claim."""

    def paid(self, charge_id: str) -> Decimal: ...

    def net(self, schedule_id: str) -> Decimal:
        """The price for this pupil, his benefit taken off."""

    def forget_change(self, charge_id: str) -> None:
        """An earlier change of class had lowered this fee: withdrawn, with its advance. Refused when the advance was used."""

    def reprice(self, charge_id: str, schedule_id: str, net: Decimal) -> None: ...

    def lower(self, charge_id: str, amount: Decimal) -> None: ...

    def stop(self, charge_id: str) -> None: ...

    def add(self, schedule_id: str) -> None: ...

    def settle(self) -> None:
        """Decisions of the direction applied again; what was paid above the price becomes an advance of the family."""
