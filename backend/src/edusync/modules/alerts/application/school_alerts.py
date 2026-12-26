"""Automatic alerts between the school's roles (owner request 2026-11-08).

« Le système doit alerter chaque fois sur des anomalies… des messages venant de la caisse… pour permettre des suivis. »

A business operation (cash closed, receipt cancelled, pupil abandoning, waiver requested…) raises its alert inside its own
transaction. The alert reaches everyone who holds the right, never the person who caused it; it is idempotent; an alert
problem never blocks the operation."""
from __future__ import annotations

import logging
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from edusync.modules.alerts.domain import alerts as say
from edusync.modules.alerts.domain.alerts import Alert
from edusync.modules.alerts.ports.alerts import AlertBox, BusinessFacts

log = logging.getLogger("edusync.alerts")


@dataclass(slots=True)
class SchoolAlerts:
    box: AlertBox
    facts: BusinessFacts

    def tell(self, school_id: UUID, alert: Alert) -> int:
        """The number of people told (0 on any problem, never raises)."""
        try:
            with self.box.apart():
                people = [u for u in self.box.people(school_id, alert.target) if str(u) != str(alert.caused_by) and not self.box.already_told(school_id, u, alert)]
                for user_id in people:
                    self.box.write(school_id, user_id, alert)
                if people:
                    self.box.send(school_id, people, alert)
                return len(people)
        except Exception:  # an alert never blocks the business operation that raised it
            log.exception("school alert skipped (%s, %s)", alert.target.category, alert.dedupe_key)
            return 0

    def cash_session_closed(self, school_id: UUID, session: Mapping[str, Any], *, cashier: str, by: UUID) -> int:
        return self.tell(school_id, say.cash_session_closed(session, cashier=cashier, by=by, receipts=self.facts.receipts_of_session(school_id, session["id"]),
                                                            fees=self.facts.fees_of_session(school_id, session["id"])))

    def cash_day_closed(self, school_id: UUID, report: Mapping[str, Any], *, by: UUID) -> int:
        return self.tell(school_id, say.cash_day_closed(report, school_id=school_id, by=by, three_months_late=self.facts.pupils_three_months_late(school_id)))

    def payment_reversed(self, school_id: UUID, reversal: Mapping[str, Any], *, reason: str, actor_name: str, by: UUID) -> int:
        return self.tell(school_id, say.payment_reversed(reversal_id=reversal["id"], receipt=reversal["receipt_number"], amount=reversal["amount"],
                                                         currency=reversal["currency"] or "CDF", kind=reversal["reversal_type"], reason=reason, actor_name=actor_name, by=by))

    def student_left(self, school_id: UUID, student_id: UUID, *, event: str, reason: str | None, by: UUID) -> int:
        pupil = self.facts.pupil(school_id, student_id) if say.tells_departure(event) else None
        return self.tell(school_id, say.student_left(pupil, student_id=student_id, event=event, reason=reason, by=by)) if pupil else 0

    def waiver_requested(self, school_id: UUID, *, dossier_id: UUID, dossier_label: str, child_names: Sequence[str], by: UUID) -> int:
        return self.tell(school_id, say.waiver_requested(dossier_id=dossier_id, dossier_label=dossier_label, child_names=child_names, by=by))
