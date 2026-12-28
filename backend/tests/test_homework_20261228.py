"""Homework: what may be given, by whom, and what the parent reads. Without database."""
from datetime import date

import pytest

from edusync.modules.parents.application.child import ChildQueries
from edusync.modules.parents.domain.homework import Task, by_day
from edusync.modules.parents.domain.opening import Closed, Opening
from edusync.modules.pedagogy.application.homework import GiveHomework, HomeworkHandler, HomeworkQueries
from edusync.modules.pedagogy.domain.homework import homework

MON, TUE = date(2026, 10, 12), date(2026, 10, 13)


def test_what_may_be_given():
    h = homework("c", "k", "  Exercices  3 et 4 \n\n page 12  ", MON, TUE)
    assert h.body == "Exercices 3 et 4\n\npage 12"
    for body, due in (("  ", TUE), ("x" * 501, TUE), ("Lire la page 3", MON), ("Lire la page 3", date(2026, 10, 1)), ("Lire la page 3", date(2027, 1, 1))):
        with pytest.raises(ValueError):
            homework("c", "k", body, MON, due)


class Desk:
    def __init__(self): self.rows, self.facts = [], []
    def teaches(self, class_id, course): return course == "MATH"
    def add(self, h): self.rows.append(h); return "h1"
    def withdraw(self, i): return i == "h1"
    def mine(self, since): self.since = since; return []
    def record(self, action, kind, i, facts): self.facts.append(action)


def test_only_his_own_courses_and_only_his_own_homework():
    desk = Desk(); h = HomeworkHandler(desk, desk)
    assert h.give(GiveHomework("c", "MATH", "Exercice 3", MON, TUE)) == {"id": "h1"}
    with pytest.raises(PermissionError):
        h.give(GiveHomework("c", "ANGLAIS", "Exercice 3", MON, TUE))
    h.withdraw("h1")
    with pytest.raises(LookupError):
        h.withdraw("of somebody else")
    assert len(desk.rows) == 1 and desk.facts == ["HOMEWORK_GIVEN", "HOMEWORK_WITHDRAWN"]
    assert HomeworkQueries(desk, TUE).mine()["today"] == TUE and desk.since == date(2026, 9, 13)


def test_the_parent_reads_the_nearest_day_first_and_today_is_over():
    wed = date(2026, 10, 14)
    out = by_day([Task("Français", "b", MON, wed), Task("Maths", "a", MON, TUE), Task("Anglais", "c", date(2026, 10, 9), MON), Task("Dessin", "d", MON, TUE)], MON)
    assert out["tomorrow"] == TUE and [(d["due_on"], [t["course"] for t in d["tasks"]]) for d in out["to_do"]] == [(TUE, ["Maths", "Dessin"]), (wed, ["Français"])]
    assert [d["due_on"] for d in out["over"]] == [MON]


def test_a_closed_door_stays_closed():
    with pytest.raises(Closed):
        ChildQueries(None, Opening(homework=False), MON).homework()
    assert Opening().with_modules(finance=True, pedagogy=False).homework is False
