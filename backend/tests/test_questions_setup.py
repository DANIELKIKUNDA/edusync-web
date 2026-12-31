"""A school that sets itself up by asking questions (document of the owner, 31/12/2026)."""
import json
import re
from pathlib import Path

import pytest

from edusync.modules.questions.domain.guides import GUIDES, find
from edusync.modules.questions.domain.question import Question, SchoolWords, Topic
from edusync.modules.questions.domain.refusals import as_question, setup, steps
from edusync.modules.questions.domain.setup_guides import LESSON_OF, PATH, SETUP, after
from edusync.modules.questions.domain.understanding import understand

ROOT = Path(__file__).resolve().parents[2]
ALL = frozenset(g.right for g in GUIDES)
BY_TITLE = {g.title: g for g in GUIDES}


@pytest.mark.parametrize("text", ["Qu'est-ce qui reste à faire pour mon école ?", "que reste-t-il à faire", "mise en service", "mon école est-elle prête ?", "comment paramétrer mon école", "comment configurer mon école ?"])
def test_what_is_left_to_do(text):
    q = understand(text, SchoolWords((), ()))
    assert isinstance(q, Question) and q.topic is Topic.SETUP, q


def test_what_is_left_to_pay_is_not_what_is_left_to_do():
    assert understand("combien reste-t-il à payer", SchoolWords((), ())).topic is Topic.UNPAID


def test_every_lesson_is_found_by_its_own_question():
    """The next step is proposed as a question: it must open that very lesson."""
    for g in GUIDES:
        q = understand(as_question(g), SchoolWords((), ()))
        assert isinstance(q, Question) and q.topic is Topic.GUIDE, (g.title, q)
        assert find(q.guide, frozenset({g.right}))[0] is g or g in find(q.guide, ALL)[1], (g.title, q.guide)


def test_the_way_has_no_hole():
    assert set(PATH) <= set(BY_TITLE) and len(set(PATH)) == len(PATH) and {g.title for g in SETUP} <= set(PATH)
    assert after("Préparer l’année scolaire")[0] == "Activer l’année scolaire" and after(PATH[-1]) == () and after("Réimprimer un reçu") == ()
    assert set(LESSON_OF.values()) <= set(PATH)


def test_every_setting_says_why_and_every_right_exists():
    registry = json.loads((ROOT / "contracts/CAPABILITY_REGISTRY.json").read_text(encoding="utf-8"))
    codes = set(re.findall(r'"code": "([a-z_.0-9]+)"', json.dumps(registry)))
    assert all(g.why for g in SETUP) and not [g.title for g in GUIDES if g.right not in codes]


def test_the_section_of_each_setting_is_one_of_the_settings():
    page = (ROOT / "frontend/src/settings_page.tsx").read_text(encoding="utf-8")
    for g in SETUP:
        if g.screen.section:
            label = re.search(rf"'([^']+)','{g.screen.section}'\]", page)
            assert label and label[1] in " ".join(g.steps), (g.title, label)


def test_the_state_of_the_school_is_told_as_it_is():
    a = setup([("IDENTITY", "Identité", "READY", ""), ("STRUCTURE", "Sections et classes", "TO_COMPLETE", "Ouvrir les classes."), ("EXTERNAL_SMS", "SMS", "NOT_APPLICABLE", "")])
    assert "1 étape" in a.sentence and [r.title for r in a.rows] == ["Sections et classes"]
    assert "prêt" in setup([("IDENTITY", "Identité", "READY", "")]).sentence


def test_a_setting_says_what_comes_before_and_why():
    notes = steps(BY_TITLE["Activer l’année scolaire"]).notes
    assert notes[0].startswith("Avant :") and notes[1].startswith("Pourquoi :")
