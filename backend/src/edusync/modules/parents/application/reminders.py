"""EduSync reminds the parents by itself, on the evenings the school chose; nobody has to think of it."""
from __future__ import annotations

from dataclasses import asdict
from datetime import date, datetime

from edusync.modules.parents.domain import notices as say
from edusync.modules.parents.domain.reminders import FROM_HOUR, UNTIL_HOUR, Rhythm, disturb, example, to_pay, tonight, upcoming, words
from edusync.modules.parents.ports.notices import Fact
from edusync.modules.parents.ports.reminders import ReminderChoices, ReminderWork
from edusync.modules.parents.ports.school import AuditTrail


def remind(work: ReminderWork, school_id: str, now: datetime) -> int:
    today = now.date()
    if not FROM_HOUR <= now.hour < UNTIL_HOUR or not work.take_evening(school_id, today):
        return 0
    rhythm, days, told = work.rhythm(school_id), work.days(school_id), 0
    found = tonight(rhythm, days, today) if days else None
    if found:
        month, step = found
        for pupil in work.owing(school_id):
            owed = to_pay(list(pupil.charges), step, month)
            if owed and disturb(pupil.family, step, today):
                for to in pupil.readers:
                    work.write(Fact(say.FEES, to, f"{step.code}:{month:%Y-%m}", {}), words(to.child, owed, step, rhythm))
                    told += 1
    work.close_evening(school_id, today, found[1].code if found else None, told)
    return told


def plan(rhythm: Rhythm, choices: ReminderChoices, today: date) -> dict:
    """What would leave, and when, with these choices: the school reads the very words before switching on."""
    days = choices.days()
    found = upcoming(rhythm.checked(), days, today) if days else []
    return {**asdict(rhythm), "next": [{"step": s.code, "on": s.on, **asdict(example(s, m, rhythm))} for m, s in found]}


def choose(rhythm: Rhythm, choices: ReminderChoices, audit: AuditTrail, school_id: str, today: date) -> dict:
    choices.save_rhythm(rhythm.checked())
    audit.record("PARENT_REMINDERS_SETTINGS", "School", school_id, asdict(rhythm))
    return plan(rhythm, choices, today)
