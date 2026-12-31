"""The analyst, the assistant and the teacher (owner, 2026-12-31): what is compared, what goes on, what is taught."""
import re
from datetime import date
from decimal import Decimal as D
from pathlib import Path

import pytest

from edusync.modules.questions.domain import analysis
from edusync.modules.questions.domain import answer as say
from edusync.modules.questions.domain.follow_up import in_conversation
from edusync.modules.questions.domain.guides import GUIDES, find, held
from edusync.modules.questions.domain.period import before, period_of
from edusync.modules.questions.domain.question import Fee, Question, SchoolClass, SchoolWords, Span, Topic, Unclear
from edusync.modules.questions.domain.rights import EXAMPLES, NEXT
from edusync.modules.questions.domain.understanding import understand

ROOT = Path(__file__).resolve().parents[2]
C = lambda label, section: SchoolClass(label, label, section, section.title())  # noqa: E731
SCHOOL = SchoolWords(classes=(C("1re A", "PRIMAIRE"), C("7e A", "SECONDAIRE"), C("7e B", "SECONDAIRE"), C("8e A", "SECONDAIRE")), fees=(Fee("m", "Minerval"), Fee("p", "Frais de pratique")))
ask = lambda text: understand(text, SCHOOL)  # noqa: E731
START, END, TODAY = date(2026, 9, 1), date(2027, 7, 2), date(2026, 12, 12)


@pytest.mark.parametrize("text, topic", [
    ("Fais le point", Topic.BRIEFING), ("Que dois-je faire aujourd'hui ?", Topic.BRIEFING), ("Comment va l'école ?", Topic.BRIEFING), ("analyse", Topic.BRIEFING),
    ("Apprends-moi à utiliser EduSync", Topic.LEARN), ("montre-moi mes leçons", Topic.LEARN), ("forme-moi", Topic.LEARN), ("Qu'est-ce que tu sais faire ?", Topic.LEARN), ("Que peux-tu faire ?", Topic.LEARN), ("aide-moi", Topic.LEARN), ("apprends-moi à ouvrir la caisse", Topic.GUIDE),
    ("Combien d'enseignants avons-nous ?", Topic.STAFF), ("combien d'ouvriers", Topic.STAFF), ("Quels stocks sont faibles ?", Topic.STOCK), ("articles épuisés", Topic.STOCK)])
def test_the_new_subjects(text, topic):
    assert isinstance(q := ask(text), Question) and q.topic is topic, q


def test_a_lesson_asked_by_its_gesture():
    found = find(ask("apprends-moi à faire l'appel").guide, frozenset({"pedagogy.attendance.take"}))[0]
    assert found and found.title == "Faire l’appel"


def test_who_owes_the_most():
    assert (ask("Quelle classe doit le plus ?").topic, ask("Quelle classe doit le plus ?").rank) == (Topic.UNPAID, "CLASS")
    assert ask("Qui doit le plus ?").rank == "PUPIL" and ask("Quelle classe a le plus d'élèves ?").topic is Topic.HEADCOUNT


@pytest.mark.parametrize("said, now, then", [
    ("combien est entré ce mois", (date(2026, 12, 1), TODAY), (date(2026, 11, 1), date(2026, 11, 12))),
    ("combien est entré le mois passé", (date(2026, 11, 1), date(2026, 11, 30)), (date(2026, 10, 1), date(2026, 10, 31))),
    ("combien est entré cette semaine", (date(2026, 12, 7), TODAY), (date(2026, 11, 30), date(2026, 12, 5))),
    ("combien est entré la semaine passée", (date(2026, 11, 30), date(2026, 12, 6)), (date(2026, 11, 23), date(2026, 11, 29))),
    ("combien est entré hier", (date(2026, 12, 11),) * 2, (date(2026, 12, 10),) * 2)])
def test_two_periods_are_compared_on_the_same_length(said, now, then):
    q = ask(said)
    period = period_of(q, TODAY, START, END)
    past = before(q, period, TODAY, START)
    assert (period.start, period.end) == now and (past.start, past.end) == then


def test_nothing_is_compared_with_the_time_before_the_school_year():
    for text, today in (("combien est entré depuis la rentrée", TODAY), ("combien est entré en septembre", TODAY)):
        q = ask(text)
        assert before(q, period_of(q, today, START, END), today, START) is None


def test_the_end_of_february_is_compared_with_the_same_days_of_january():
    q, today = ask("combien est entré ce mois"), date(2027, 3, 31)
    past = before(q, period_of(q, today, START, END), today, START)
    assert (past.start, past.end) == (date(2027, 2, 1), date(2027, 2, 28))


def test_a_percentage_is_never_taken_of_nothing():
    assert analysis.change(D(120), D(100)) == ("MORE", 20) and analysis.change(D(50), D(100)) == ("LESS", 50) and analysis.change(D(100), D(100)) == ("SAME", 0)
    assert analysis.change(D(5), D(0)) is None


def test_shares_and_where_to_begin():
    assert analysis.shares([("a", D(1)), ("b", D(3)), ("c", D(0))]) == [("b", D(3), 75), ("a", D(1), 25)]
    assert analysis.shares([("a", D(5)), ("b", D(-1))]) == []
    owe = lambda *v: [{"label": str(i), "remaining": D(x)} for i, x in enumerate(v)]                 # noqa: E731
    assert analysis.where_to_begin(owe(10, 60, 10, 20)) == (["1"], 60)
    assert analysis.where_to_begin(owe(*[10] * 10)) is None and analysis.where_to_begin(owe(90, 10)) is None


def test_the_comparison_is_said_in_plain_words():
    q = ask("combien est entré ce mois")
    p = period_of(q, TODAY, START, END)
    text = say.received(q, {"CDF": 120000}, p, then={"CDF": 100000}, past=before(q, p, TODAY, START)).sentence
    assert "20 % de plus qu’en novembre, aux mêmes dates (100 000 FC)" in text.replace("\u00a0", " ").replace("\u202f", " "), text


def test_going_on_from_the_question_before():
    first = "Combien d'élèves n'ont pas payé septembre ?"
    q, on = in_conversation("et en 7e ?", [first], SCHOOL)
    assert on and q.topic is Topic.UNPAID and q.month == 9 and [c.label for c in q.classes] == ["7e A", "7e B"]
    q, on = in_conversation("et octobre ?", [first, "et en 7e ?"], SCHOOL)
    assert on and q.month == 10 and [c.label for c in q.classes] == ["7e A", "7e B"]
    q, on = in_conversation("et le mois passé ?", ["combien est entré ce mois"], SCHOOL)
    assert on and q.topic is Topic.RECEIVED and q.span is Span.LAST_MONTH


def test_a_new_question_does_not_go_on():
    q, on = in_conversation("qui est absent aujourd'hui ?", ["combien d'élèves n'ont pas payé en 7e"], SCHOOL)
    assert not on and q.topic is Topic.ABSENCES and not q.classes


@pytest.mark.parametrize("text, first", [
    ("et le transport ?", "combien d'élèves n'ont pas payé septembre"), ("et en 12e ?", "combien d'élèves n'ont pas payé"), ("et en 7e ?", "combien est entré ce mois"), ("et en 7e ?", "fais le point"),
    ("et les filles ?", "combien d'élèves n'ont pas payé"), ("et en 7e ?", "bonjour")])
def test_what_cannot_go_on_is_refused(text, first):
    assert isinstance(in_conversation(text, [first], SCHOOL)[0], Unclear)


def test_every_question_proposed_is_understood():
    for topic, text in EXAMPLES:
        assert isinstance(q := ask(text), Question) and q.topic is topic, (text, q)
    first = {t: x for t, x in EXAMPLES} | {Topic.UNPAID: "qui n'a pas payé", Topic.SPENT: "combien avons-nous dépensé ce mois", Topic.ENROLLED: "combien d'élèves inscrits ce mois"}
    for before_, nexts in NEXT.items():
        for topic, text in nexts:
            q, _ = in_conversation(text, [first[before_]], SCHOOL)
            assert isinstance(q, Question) and q.topic is topic, (before_, text, q)


def test_every_button_named_by_a_lesson_exists_on_the_screens():
    """A lesson that names a button nobody finds is worse than none."""
    written = "\n".join(f.read_text(encoding="utf-8") for f in (ROOT / "frontend/src").rglob("*.tsx")) + (ROOT / "backend/src/edusync/modules/access/application/projection.py").read_text(encoding="utf-8")
    written = written.replace("&amp;", "&")
    names = {n for g in GUIDES for s in g.steps for n in re.findall(r"«\s*([^»]+?)\s*»", s)}
    assert len(names) > 20
    assert not [n for n in names if not re.search(rf"""[>'"`}}]\s*(?:\+ )?{re.escape(n)}\s*[<'"`]""", written)]


def test_a_lesson_begins_with_the_menu():
    """The screens put the name of the person's own menu there (« Centre financier » for a cashier)."""
    from edusync.modules.access.application.projection import NAVIGATION
    labels = {label for _, label, _, _ in NAVIGATION} | {"Élèves"}
    for g in GUIDES:
        assert (m := re.match(r"Ouvrez « ([^»]+) »", g.steps[0])) and m[1] in labels, g.title


def test_the_lessons_are_those_of_the_rights():
    assert held(frozenset()) == () and [g.title for g in held(frozenset({"finance.cash.open"}))] == ["Ouvrir la caisse"]
