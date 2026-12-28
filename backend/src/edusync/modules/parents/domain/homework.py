"""The homework of a child as his parent reads it: what is still to do, day by day; then what is over. Pure."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from itertools import groupby

OVER = timedelta(days=14)


@dataclass(frozen=True, slots=True)
class Task:
    course: str
    body: str
    given_on: date
    due_on: date


def by_day(tasks: list[Task], today: date) -> dict:
    """What is asked for today is no longer to do at home: it is over."""
    def days(some, latest_first=False):
        ordered = sorted(some, key=lambda t: t.due_on, reverse=latest_first)
        return [{"due_on": day, "tasks": [{"course": t.course, "body": t.body, "given_on": t.given_on} for t in group]}
                for day, group in groupby(ordered, key=lambda t: t.due_on)]
    return {"tomorrow": today + timedelta(days=1), "to_do": days(t for t in tasks if t.due_on > today), "over": days((t for t in tasks if t.due_on <= today), True)}
