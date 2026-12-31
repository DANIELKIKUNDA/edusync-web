"""The training book: many human ways to ask one thing, all understood alike; and what must stay refused (owner, 01/01/2027)."""
from dataclasses import replace
from pathlib import Path

import pytest

from edusync.modules.questions.domain.question import Fee, Question, SchoolClass, SchoolWords, Span, Topic, Unclear
from edusync.modules.questions.domain.rights import NEEDED
from edusync.modules.questions.domain.saying import _same, meant, said
from edusync.modules.questions.domain.understanding import understand

C = lambda label, section: SchoolClass(label, label, section, section.title())  # noqa: E731
SCHOOL = SchoolWords((C("1re maternelle A", "MATERNELLE"), C("1re A", "PRIMAIRE"), C("2e A", "PRIMAIRE"), C("7e A", "SECONDAIRE"), C("7e B", "SECONDAIRE"), C("1re CG A", "SECONDAIRE")),
                     (Fee("m", "Minerval"), Fee("i", "Inscription")))
RIGHTS = frozenset(x for v in NEEDED.values() for x in v) | {"pedagogy.attendance.read"}
LINES = [line.strip() for line in (Path(__file__).parent / "questions_corpus.txt").read_text(encoding="utf-8").splitlines() if line.strip() and not line.startswith("#")]
ASKED = [line[2:] for line in LINES if line.startswith("= ")]
REFUSED = [line[2:] for line in LINES if line.startswith("! ")]


def plain(q):
    """What the person typed wrong, and « cette année » where only this year is counted, change nothing."""
    if isinstance(q, Unclear):
        return q
    return replace(q, corrected=(), span=None if q.span is Span.YEAR and q.topic in (Topic.DEPARTURES, Topic.HEADCOUNT, Topic.CLASSES) else q.span)


def test_every_way_of_asking_is_the_same_question():
    wrong, model = [], None
    for line in LINES:
        if line.startswith("= "):
            model = plain(understand(line[2:], SCHOOL))
            assert isinstance(model, Question), line
        elif not line.startswith("! ") and plain(understand(line, SCHOOL)) != model:
            wrong.append((line, understand(line, SCHOOL)))
    assert not wrong, wrong


@pytest.mark.parametrize("text", REFUSED)
def test_what_would_be_a_true_figure_for_another_question_stays_refused(text):
    assert isinstance(understand(text, SCHOOL), Unclear), understand(text, SCHOOL)


def test_what_is_said_back_is_the_same_question():
    for text in ASKED:
        q = understand(text, SCHOOL)
        if q.topic not in (Topic.PUPIL_ACCOUNT, Topic.GUIDE):
            assert _same(understand(said(q), SCHOOL), q), (text, said(q))


def test_a_word_not_known_is_answered_by_the_nearest_question_never_by_a_figure():
    text = "combien d'élèves zigzaguent en 7e"
    q = understand(text, SCHOOL)
    assert isinstance(q, Unclear) and meant(text, q, SCHOOL, RIGHTS)[0] == "Combien d’élèves en 7e ?"
    assert meant(text, q, SCHOOL, frozenset()) == ()                      # only what this person may ask


def test_a_not_is_never_left_out():
    text = "combien d'élèves n'ont pas zigzagué septembre"
    assert "Combien d’élèves en septembre ?" not in meant(text, understand(text, SCHOOL), SCHOOL, RIGHTS)


def test_the_verb_is_not_the_class_a():
    assert len(understand("la 7e a combien d'élèves", SCHOOL).classes) == 2 and len(understand("combien d'élèves en 7e A", SCHOOL).classes) == 1
