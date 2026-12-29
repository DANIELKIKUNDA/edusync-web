"""Automatic commercial lifecycle, deliberately independent from school fee collection."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Any

from edusync.modules.subscriptions.domain.billing import AUTOMATIC_REASON, expected_status, modules_status
from edusync.modules.subscriptions.domain.subscription import SubscriptionStatus
from edusync.modules.subscriptions.ports.billing import DeadlineBook


@dataclass(slots=True)
class DeadlinesHandler:
    book: DeadlineBook
    blocking: bool

    def run(self, today: date) -> dict[str, Any]:
        """Every subscription, once."""
        out: dict[str, Any] = {"skipped": False, "subscriptions": 0, "invoices": 0, "payments_expired": 0, "transitions": []}
        if not self.book.take_turn():
            return {**out, "skipped": True}
        out["invoices"], out["payments_expired"] = self.book.mark_overdue(today), self.book.expire_payments()
        running = self.book.running_subscriptions()
        out["subscriptions"] = len(running)
        for s in running:
            old = SubscriptionStatus(s["status"])
            new = expected_status(current=old, period_end=s["current_period_end"], grace_days=s["grace_days"], today=today)
            if new == old:
                continue
            self.book.move(s, new.value, modules_status=modules_status(new, blocking=self.blocking), keep_open=not self.blocking, reason=AUTOMATIC_REASON)
            out["transitions"].append({"subscription_id": str(s["id"]), "from": old.value, "to": new.value})
        return out
