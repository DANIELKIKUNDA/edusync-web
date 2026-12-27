"""Once a day: look at every school of an organisation, write what changed, ring who must know. Nothing here decides."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from uuid import UUID

from edusync.modules.organisations.domain.followup import follow, is_time, ring
from edusync.modules.organisations.domain.policy import MONEY
from edusync.modules.organisations.domain.signals import Observed, observe
from edusync.modules.organisations.ports.reading import Portfolio, SchoolAccounts, SchoolCounts
from edusync.modules.organisations.ports.watch import SchoolLives, WatchBook


@dataclass(slots=True)
class WatchHandler:
    book: WatchBook
    portfolio: Portfolio
    counts: SchoolCounts
    accounts: SchoolAccounts
    lives: SchoolLives

    def __call__(self, organisation_id: UUID, now: datetime) -> int | None:
        """How many people were rung; None when there was nothing to do now."""
        today = now.date()
        if not is_time(now) or not self.book.take_day(today):
            return None
        policy, schools = self.book.policy(), self._schools(organisation_id, today)
        self.book.measure(schools, today)
        changes = follow(self.book.open_signals(), observe(schools, policy, today), schools, today)
        self.book.keep(changes.kept)
        open_now, rung = self.book.open_signals(), 0
        for person in self.book.people() if schools else ():
            words = ring(person, changes.told, open_now, today)
            if words:
                self.book.ring(person.user_id, words)
                rung += 1
        return rung

    def _schools(self, organisation_id: UUID, today: date) -> list[Observed]:
        policy, rows = self.book.policy(), list(self.portfolio.schools(organisation_id))
        sees = {r["id"]: policy.visible_at(r["modules"]) for r in rows}
        paying = [r for r in rows if MONEY in sees[r["id"]]]
        money = {r["id"]: found for r, found in zip(paying, self.accounts.of(paying))}
        before = self.book.before(today)
        return [Observed(r["id"], r["name"], sees[r["id"]], figures, life, money.get(r["id"]), before.get(r["id"]))
                for r, figures, life in zip(rows, self.counts.of(rows), self.lives.of(rows, today))]
