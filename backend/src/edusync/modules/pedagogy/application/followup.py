"""Follow-up of grade entry (V2 lot 3c, owner 2026-11-22: « encore plus de facilité »).

One notification per teacher, never twice the same day for the same text. The periodic pass (schools with the module
only) reminds 3 days before a period ends the teachers who have not finished."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any
from uuid import UUID

from edusync.modules.pedagogy.domain.followup import REMIND_DAYS_BEFORE_END, reminder, unfinished
from edusync.modules.pedagogy.ports.reminders import FollowupReader, PedagogyBell


@dataclass(slots=True)
class FollowupQueries:
    reader: FollowupReader

    def missing(self, year_id: UUID, structure: str, period: str) -> list[dict[str, Any]]:
        return unfinished(self.reader.cells(year_id, structure, period), period)


@dataclass(slots=True)
class RemindTeachersHandler:
    reader: FollowupReader
    bell: PedagogyBell

    def remind(self, teachers: list[dict[str, Any]], *, deadline: date | None = None) -> int:
        return sum(self.bell.tell(t["user_id"], *reminder(t["items"], deadline), not_again_within_days=1) for t in teachers)

    def before_the_end(self, today: date) -> int:
        """Silent when nothing is due."""
        year = self.reader.active_year()
        if year is None:
            return 0
        late = FollowupQueries(self.reader)
        return sum(self.remind(late.missing(year, p["structure"], p["code"]), deadline=p["ends_on"])
                   for p in self.reader.periods_ending(year, today, today + timedelta(days=REMIND_DAYS_BEFORE_END)))
