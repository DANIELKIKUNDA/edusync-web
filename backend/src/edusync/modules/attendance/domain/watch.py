"""Which pupils the school should follow closely, and why (owner, 2026-12-25). Pure rules.

Four signs, each said in plain words. A pupil who misses one day out of ten is the sign schools use in many countries. A day
sent home for unpaid fees never counts: the school itself sent him home. Once the family was contacted, the pupil leaves the
list until he is absent or late again.
"""
from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, timedelta

from edusync.modules.attendance.domain.school_days import SchoolDays

RECENT = 30                 # days back for « ces 30 derniers jours »
IN_A_ROW, UNJUSTIFIED, LATES = 2, 3, 5
OFTEN_ABSENT, OFTEN_DAYS, OFTEN_SHARE = 4, 20, 10     # absences, days called at least, per cent
STILL_NEWS = 14             # an absence older than that is no longer « depuis »
FEES = "FEES"
CALL, MESSAGE, MEETING, UNREACHABLE = "CALL", "MESSAGE", "MEETING", "UNREACHABLE"
HOW = {CALL: "Appelée", MESSAGE: "Message envoyé", MEETING: "Reçue à l’école", UNREACHABLE: "Injoignable"}


@dataclass(frozen=True, slots=True)
class Day:
    """One day this pupil was called. `excuse`: the reason noted for that day, if any."""
    day: date
    absent: bool
    late: bool
    excuse: str | None = None


@dataclass(frozen=True, slots=True)
class Sign:
    code: str
    count: int
    since: date
    out_of: int = 0


@dataclass(frozen=True, slots=True)
class Watched:
    signs: tuple[Sign, ...]
    last_fact: date                  # the last absence or late that counts
    to_justify: tuple[date, date] | None


def history_of(called: Iterable[tuple[date, bool, bool]], excused: list[tuple[date, date, str]], days: SchoolDays, today: date) -> list[Day]:
    """`called`: day, absent, late. `excused`: first day, last day, reason. Only the days of class that have come."""
    return [Day(d, absent, late, next((r for a, b, r in excused if a <= d <= b), None) if absent else None)
            for d, absent, late in called if d <= today and days.closed(d) is None]


def look(history: Iterable[Day], today: date) -> Watched | None:
    days = sorted((d for d in history if not (d.absent and d.excuse == FEES)), key=lambda d: d.day)
    absences = [d for d in days if d.absent]
    recent = [d for d in days if d.day > today - timedelta(days=RECENT)]
    signs = []

    run: list[Day] = []
    for d in reversed(days):
        if not d.absent:
            break
        run.append(d)
    if len(run) >= IN_A_ROW and run[0].excuse is None and run[0].day >= today - timedelta(days=STILL_NEWS):
        signs.append(Sign("IN_A_ROW", len(run), run[-1].day))
    unexcused = [d for d in recent if d.absent and d.excuse is None]
    if len(unexcused) >= UNJUSTIFIED and len(unexcused) > (signs[0].count if signs else 0):
        signs.append(Sign("UNJUSTIFIED", len(unexcused), unexcused[0].day))
    if len(absences) >= OFTEN_ABSENT and len(days) >= OFTEN_DAYS and len(absences) * 100 >= len(days) * OFTEN_SHARE:
        signs.append(Sign("OFTEN", len(absences), days[0].day, len(days)))
    lates = [d for d in recent if d.late and not d.absent]
    if len(lates) >= LATES:
        signs.append(Sign("LATE", len(lates), lates[0].day))
    if not signs:
        return None
    facts = [d.day for d in days if (d.absent and d.excuse is None) or (d.late and not d.absent)] or [d.day for d in absences]
    return Watched(tuple(signs), max(facts), (unexcused[0].day, unexcused[-1].day) if unexcused else None)


def to_contact(w: Watched, contacted_on: date | None) -> bool:
    """A family already contacted is left in peace until something new happens."""
    return contacted_on is None or w.last_fact > contacted_on


def urgency(w: Watched) -> tuple[int, int, int]:
    """Smallest first: absent now, then unjustified absences, then the others."""
    count = {s.code: s.count for s in w.signs}
    return -count.get("IN_A_ROW", 0), -count.get("UNJUSTIFIED", 0), -count.get("OFTEN", 0) - count.get("LATE", 0)


def say(s: Sign) -> str:
    """For the member of the school."""
    if s.code == "IN_A_ROW":
        return f"Absent {s.count} jours de suite, depuis le {s.since:%d/%m}"
    if s.code == "UNJUSTIFIED":
        return f"{s.count} absences non justifiées depuis le {s.since:%d/%m}"
    if s.code == "OFTEN":
        return f"Absent {s.count} jours sur {s.out_of} depuis la rentrée"
    return f"{s.count} retards depuis le {s.since:%d/%m}"


def check_contact(how: str, note: str) -> str:
    if how not in HOW:
        raise ValueError("Choisissez comment la famille a été contactée.")
    return " ".join((note or "").split())[:200]
