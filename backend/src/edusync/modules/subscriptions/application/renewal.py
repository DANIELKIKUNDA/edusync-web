"""EduSync issues the invoices of the coming period and reminds the schools, without anybody asking."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime

from edusync.modules.subscriptions.domain.reminders import to_managers, to_school
from edusync.modules.subscriptions.domain.renewal import OFFICE_HOURS, due_day, periods_to_bill, step_reached
from edusync.modules.subscriptions.ports.renewal import Bell, RenewalBook


@dataclass(slots=True)
class RenewalHandler:
    book: RenewalBook
    bell: Bell

    def issue(self, today: date) -> int:
        """Recorded before anybody is told: the two steps never share a transaction."""
        if not self.book.take_turn():
            return 0
        issued = 0
        for s in self.book.running():
            for period in periods_to_bill(s.renewal, s.billed, today):
                self.book.issue(s.id, period, due_day(period, today))
                issued += 1
        return issued

    def remind(self, now: datetime) -> int:
        """`now` is the hour of the schools."""
        today, sent = now.date(), 0
        if now.hour not in OFFICE_HOURS or not self.book.take_turn():
            return sent
        for unpaid in self.book.unpaid():
            step = step_reached(unpaid.claim.due_on, today)
            if step is None or step in unpaid.told:
                continue
            people = self.bell.school(unpaid, step, *to_school(unpaid.claim, step, today))
            if step.late or not people:
                self.bell.managers(unpaid, step, *to_managers(unpaid.claim, today, unpaid.phone, reached=people > 0))
            self.book.note(unpaid.id, step, people)
            sent += 1
        return sent
