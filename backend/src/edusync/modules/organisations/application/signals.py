"""The page « Alertes » of an organisation: what is open, what is settled, what this person has not seen yet."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

from edusync.modules.organisations.domain.followup import SHOWN_AFTER, Signal, is_new, visible
from edusync.modules.organisations.domain.members import OrganisationActor
from edusync.modules.organisations.domain.policy import MONEY
from edusync.modules.organisations.domain.signals import URGENT
from edusync.modules.organisations.ports.watch import SeenBook, SignalReader


@dataclass(slots=True)
class SignalQueries:
    reader: SignalReader
    actor: OrganisationActor

    def mine(self, today: date) -> dict[str, Any]:
        told = self.reader.told(self.actor.organisation_id, self.actor.user_id)
        rows = self.reader.recent(self.actor.organisation_id, today - timedelta(days=SHOWN_AFTER))
        names = {id(s): name for s, name in rows}
        shown = visible(self.actor, (s for s, _name in rows))

        def line(s: Signal) -> dict[str, Any]:
            return {"id": str(s.id), "school": {"id": str(s.school_id), "name": names[id(s)]}, "urgent": s.level == URGENT, "title": s.title, "body": s.body, "since": s.first_on,
                    "settled_on": s.settled_on, "new": is_new(s, told.seen_at, told.checked_at), "opens": "money" if s.subject == MONEY else "counts"}
        open_now = [line(s) for s in shown if s.settled_on is None]
        return {"checked_at": told.checked_at, "open": open_now, "settled": [line(s) for s in shown if s.settled_on], "unseen": sum(1 for x in open_now if x["new"])}


@dataclass(slots=True)
class SeenHandler:
    book: SeenBook
    actor: OrganisationActor

    def __call__(self) -> None:
        self.book.opened(self.actor.organisation_id, self.actor.user_id)
