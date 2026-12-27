"""One problem is told once, again only when it gets worse, and its end is said too. Nobody reads a bell that always rings."""
from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass, replace
from datetime import date, datetime
from uuid import UUID

from edusync.modules.organisations.domain.members import OrganisationActor
from edusync.modules.organisations.domain.signals import SUBJECT_OF, URGENT, Observation, Observed

FROM_HOUR, UNTIL_HOUR = 7, 20
CALM_DAYS = 2                        # gone for two days before it is said to be over: a figure on the limit does not blink
SHOWN_AFTER = 14                     # days a settled problem stays on the screen


@dataclass(frozen=True, slots=True)
class Signal:
    """A problem of a school, from the day it appears to the day it is settled."""
    school_id: UUID
    kind: str
    level: str
    measure: float
    title: str
    body: str
    first_on: date
    last_on: date
    told_on: date
    told_level: str
    told_measure: float
    settled_on: date | None = None
    id: UUID | None = None

    @property
    def subject(self) -> str:
        return SUBJECT_OF[self.kind]

    @classmethod
    def new(cls, seen: Observation, today: date) -> "Signal":
        return cls(seen.school_id, seen.kind, seen.level, seen.measure, seen.title, seen.body, today, today, today, seen.level, seen.measure)

    def again(self, seen: Observation, today: date) -> "Signal":
        now = replace(self, level=seen.level, measure=seen.measure, title=seen.title, body=seen.body, last_on=today)
        worse = (seen.level == URGENT and self.told_level != URGENT) or (seen.measure >= self.told_measure * 1.25 and seen.measure - self.told_measure >= 2)
        return replace(now, told_on=today, told_level=seen.level, told_measure=seen.measure) if worse else now


@dataclass(frozen=True, slots=True)
class Changes:
    kept: tuple[Signal, ...]         # everything to write down, the new ones included
    told: tuple[Signal, ...]         # new, or worse than what was told


def follow(before: Iterable[Signal], seen: Iterable[Observation], schools: Sequence[Observed], today: date) -> Changes:
    now, here = {(o.school_id, o.kind): o for o in seen}, {s.id: s for s in schools}
    kept: list[Signal] = []
    for old in before:
        found = now.pop((old.school_id, old.kind), None)
        if found:
            kept.append(old.again(found, today))
        elif old.school_id not in here:                                        # the school left the organisation
            kept.append(replace(old, settled_on=today))
        elif here[old.school_id].readable(old.subject) and (today - old.last_on).days >= CALM_DAYS:
            kept.append(replace(old, settled_on=today))
    kept += [Signal.new(o, today) for o in now.values()]
    return Changes(tuple(kept), tuple(s for s in kept if s.told_on == today and s.settled_on is None))


def is_time(now: datetime) -> bool:
    return FROM_HOUR <= now.hour < UNTIL_HOUR


def is_new(signal: Signal, seen_at: datetime | None, checked_at: datetime | None) -> bool:
    """Told since this person last opened the page."""
    if signal.settled_on is not None:
        return False
    return seen_at is None or signal.told_on > seen_at.date() or (signal.told_on == seen_at.date() and checked_at is not None and seen_at < checked_at)


def visible(actor: OrganisationActor, signals: Iterable[Signal]) -> list[Signal]:
    """The urgent first, then the oldest: what waits the longest. Never a subject this person may not see."""
    return sorted((s for s in signals if s.subject in actor.sees), key=lambda s: (s.level != URGENT, s.first_on, s.title, str(s.school_id)))


def _count(n: int, one: str, many: str) -> str:
    return f"{n} {many if n > 1 else one}"


def ring(actor: OrganisationActor, told: Iterable[Signal], open_now: Iterable[Signal], today: date) -> str | None:
    """The one sentence of the phone, or silence: at once what is urgent; the rest waits for Monday. A lock screen may be read
    by anybody: no name of a school, no figure of it."""
    current = visible(actor, open_now)
    urgent = [s for s in visible(actor, told) if s.level == URGENT]
    if today.weekday() == 0:
        if not current:
            return "Résumé de la semaine : rien à signaler"
        high = sum(1 for s in current if s.level == URGENT)
        parts = ([_count(high, "urgente", "urgentes")] if high else []) + ([f"{len(current) - high} à surveiller"] if len(current) > high else [])
        return f"Résumé de la semaine : alertes, {' et '.join(parts)}"
    return _count(len(urgent), "alerte urgente dans vos écoles", "alertes urgentes dans vos écoles") if urgent else None
