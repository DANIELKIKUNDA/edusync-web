"""The training book: many human ways to ask one thing, all understood alike; and what must stay refused (owner, 01/01/2027)."""

from dataclasses import replace

import pytest

from edusync.modules.questions.domain.question import Question, Topic, Unclear
from edusync.modules.questions.domain.rights import NEEDED
from edusync.modules.questions.domain.saying import _same, meant, said
from edusync.modules.questions.domain.follow_up import in_conversation
from edusync.modules.questions.domain.training import SAMPLE as SCHOOL, heard, lines, plain, sentence_lesson, tried, word_lesson
from edusync.modules.questions.domain.understanding import understand
from edusync.shared.domain.errors import RuleViolation

RIGHTS = frozenset(x for v in NEEDED.values() for x in v) | {"pedagogy.attendance.read"}
LINES = lines()
ASKED = [line[2:] for line in LINES if line.startswith("= ")]
REFUSED = [line[2:] for line in LINES if line.startswith("! ")]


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


@pytest.mark.parametrize("name", ["Petit", "Petit Alice", "Général", "Chef Mbala", "Frère Mulumba", "Valeur", "Monde Junior", "Cours Alice"])
def test_a_pupil_may_be_called_by_a_common_word(name):
    q = understand(f"combien doit {name}", SCHOOL)
    assert q.topic is Topic.PUPIL_ACCOUNT and len(q.name.split()) == len(name.split()), q


def test_the_verb_is_not_the_class_a():
    assert len(understand("la 7e a combien d'élèves", SCHOOL).classes) == 2 and len(understand("combien d'élèves en 7e A", SCHOOL).classes) == 1


def _heard(text, names=()):
    return heard(text, understand(text, SCHOOL), set(names))


def test_the_team_never_reads_a_name_or_a_number():
    assert _heard("combien d'élèves zigzaguent en 7e").words == "combien eleves zigzaguent en 7e"
    assert _heard("kasongo zigzague combien", ["kasongo"]).words == "••• zigzague combien"
    assert "kasongo" not in _heard("kassongo zigzague combien", ["kasongo"]).words              # misspelt
    assert "mbuyi" not in _heard("est-ce que Mbuyi zigzague").words                              # nobody of that name: the capital says it
    assert "0991234567" not in _heard("zigzague 0991234567").words
    assert _heard("alpha beta gamma delta epsilon") is None                                     # too much is unknown: it may say anything
    assert _heard("combien d'élèves en 9e") is None                                             # understood: this class does not exist


def test_an_answer_said_wrong_hides_the_pupil():
    q = understand("combien doit Kabongo Amani", SCHOOL)
    assert heard("combien doit kabongo amani", q, ()).words == "combien doit •••"


def test_a_word_taught_gives_the_same_answer_as_the_word_it_means():
    school = replace(SCHOOL, taught=(word_lesson("bambins", "élèves"),))
    assert plain(understand("combien de bambins en 7e", school)) == plain(understand("combien d'élèves en 7e", SCHOOL))
    assert isinstance(understand("combien de bambins en 7e", SCHOOL), Unclear)
    q, on = in_conversation("et les bambins de 7e ?", ["combien de bambins avons-nous"], school)
    assert isinstance(q, Question) and len(q.classes) == 2


def test_a_sentence_taught_is_that_question_only():
    s = sentence_lesson("ça roule chez nous", "fais le point")
    school = replace(SCHOOL, taught=(s,))
    assert understand("ça roule chez nous ?", school).topic is Topic.BRIEFING
    assert isinstance(understand("ça roule chez nous en 7e", school), Unclear)


@pytest.mark.parametrize("said_, means", [
    ("pas", "élèves"), ("sauf", ""), ("jamais", "pas"), ("élèves", "classes"), ("12", "élèves"), ("", "élèves"), ("bambins", "zorglub"), ("bambins", "pas"), ("transport", ""), ("malades", "")])
def test_what_would_give_a_false_figure_cannot_be_taught(said_, means):
    with pytest.raises(RuleViolation):
        word_lesson(said_, means)


@pytest.mark.parametrize("said_, means", [("combien d'élèves avons-nous", "fais le point"), ("ça roule", "zigzag"), ("ça roule", "combien doit kabongo amani"), ("••• roule fort", "fais le point"),
                                          ("qui est le meilleur élève", "qui doit le plus")])
def test_a_sentence_that_cannot_be_taught(said_, means):
    with pytest.raises(RuleViolation):
        sentence_lesson(said_, means)


def test_the_lesson_is_tried_before_it_is_kept():
    assert tried("combien bambins en 7e", word_lesson("bambins", "élèves"), ()).question == "Combien d’élèves en 7e ?"
    assert tried("combien bambins zigzaguent", word_lesson("bambins", "élèves"), ()).unknown == ("zigzaguent",)
