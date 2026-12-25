"""La barre du bas suit le travail de chaque jour (propriétaire, 25/12/2026)."""
from __future__ import annotations

from edusync.modules.access.application.projection import navigation
from edusync.modules.access.domain.daily_tasks import daily_tasks

TEACHER = {"pedagogy.conduct.report", "pedagogy.teaching.own.read", "pedagogy.attendance.take"}
DISCIPLINE = {"pedagogy.conduct.report", "pedagogy.conduct.manage", "pedagogy.attendance.take", "pedagogy.attendance.read"}
PREFET = {"pedagogy.conduct.report", "pedagogy.grades.read", "pedagogy.attendance.read"}
STUDIES = PREFET | {"pedagogy.attendance.take"}


def bar(caps, calls=False, payments=False):
    return [t.label for t in daily_tasks(set(caps), calls_a_class=calls, follows_payments=payments) if t.in_bar]


def menu(caps, calls=False, payments=False):
    return [t.label for t in daily_tasks(set(caps), calls_a_class=calls, follows_payments=payments) if not t.in_bar]


def test_the_three_bars_the_owner_accepted():
    assert bar(TEACHER, calls=True) == ["Appel", "Cotes", "Conduite"]
    assert bar(TEACHER) == ["Cotes", "Conduite"] and menu(TEACHER) == ["Bulletins"]
    assert bar(DISCIPLINE) == ["Appel", "Conduite"]


def test_the_school_opens_the_payments_and_the_button_comes_by_itself():
    assert bar(TEACHER, calls=True, payments=True) == ["Appel", "Cotes", "Paiements"]
    assert menu(TEACHER, calls=True, payments=True) == ["Conduite", "Bulletins"]
    assert bar(TEACHER, payments=True) == ["Cotes", "Paiements", "Conduite"]
    assert bar(DISCIPLINE, payments=True) == ["Appel", "Conduite", "Paiements"]


def test_the_leaders_of_a_section():
    assert bar(PREFET, payments=True) == ["Paiements", "Présences", "Cotes"]
    assert bar(PREFET | {"finance.recovery.monthly.read", "finance.recovery.tab.unpaid"}) == ["Impayés", "Présences", "Cotes"]
    # the school closed the list of the unpaid to him: the recovery stays, never a button that opens nothing
    assert bar(PREFET | {"finance.recovery.monthly.read"}) == ["Recouvrement", "Présences", "Cotes"]
    assert bar(STUDIES) == ["Appel", "Cotes", "Conduite"]


def test_the_others_keep_their_bar():
    assert daily_tasks({"pedagogy.grades.read", "pedagogy.attendance.read"}, calls_a_class=False, follows_payments=False) == []   # administrator, promoteur
    assert daily_tasks(PREFET | {"finance.checkout.collect"}, calls_a_class=False, follows_payments=True) == []                     # also at the desk


def test_the_payments_screen_is_in_the_menu_only_for_whom_the_school_opened_it():
    keys = lambda caps, opened: [n["key"] for n in navigation(caps, follows_payments=opened)]      # noqa: E731
    assert "standing" in keys(TEACHER, True) and "standing" not in keys(TEACHER, False)
    assert "standing" not in keys(TEACHER | {"finance.recovery.monthly.read"}, True)               # he has the full list « Impayés »
