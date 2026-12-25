"""Présences, étape 2 : la conduite suit l'appel (propriétaire, 24/12/2026) — trois jours d'école pour justifier."""
from __future__ import annotations

from datetime import date

from edusync.modules.attendance.domain.conduct import ABSENCE, LATE, Fact, Missed, facts, time_is_up
from edusync.modules.attendance.domain.school_days import DayOff, SchoolDays

DAYS = SchoolDays(date(2026, 9, 1), date(2027, 7, 2), off=(DayOff("Noël", date(2026, 12, 21), date(2027, 1, 9)),))
MON = date(2026, 11, 2)


def day(n: int) -> date:
    return date(2026, 11, n)


def test_three_whole_days_of_class_to_justify():
    assert not time_is_up(DAYS, MON, day(5))                 # Tuesday, Wednesday passed; Thursday is running
    assert time_is_up(DAYS, MON, day(6))                     # Friday: three whole days
    assert not time_is_up(DAYS, day(5), day(10))             # the week-end does not count
    assert time_is_up(DAYS, day(5), day(11))
    assert not time_is_up(DAYS, date(2026, 12, 18), date(2027, 1, 13)) and time_is_up(DAYS, date(2026, 12, 18), date(2027, 1, 14))    # nor the holidays


def test_a_justification_gives_the_points_back_and_nothing_counts_twice():
    absent, late = Missed("a", "c", MON, True, False), Missed("b", "c", MON, False, True)
    today = day(20)
    assert facts(DAYS, today, [absent, late], [], set()) == [Fact("a", "c", MON, ABSENCE), Fact("b", "c", MON, LATE)]
    assert facts(DAYS, today, [absent, late], [("a", MON, MON), ("b", MON, day(3))], set()) == []
    assert facts(DAYS, today, [absent, late], [("a", day(3), day(4))], {("b", MON, LATE)}) == [Fact("a", "c", MON, ABSENCE)]


def test_what_is_not_an_absence():
    left_before_the_exit = Missed("a", "c", MON, False, False)
    sunday = Missed("a", "c", day(8), True, False)
    assert facts(DAYS, day(20), [left_before_the_exit, sunday], [], set()) == []
    assert facts(DAYS, MON, [Missed("a", "c", MON, True, False), Missed("b", "c", MON, False, True)], [], set()) == [Fact("b", "c", MON, LATE)]
