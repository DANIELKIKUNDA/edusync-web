"""« Comment… ? » gives the same lesson with and without network: contracts/QUESTION_POCKET.json is read by this test and by
frontend/tests/questions_pocket.test.ts. After a change of the lessons or of the words: python backend/tests/test_questions_pocket.py"""
from __future__ import annotations

import json
from pathlib import Path

from edusync.modules.questions.domain.guides import GUIDES, find, held
from edusync.modules.questions.domain.phrasing import Saying
from edusync.modules.questions.domain.pocket import pocket
from edusync.modules.questions.domain.question import Question, Topic
from edusync.modules.questions.domain.refusals import as_question
from edusync.modules.questions.domain.training import SAMPLE
from edusync.modules.questions.domain.understanding import understand
from dataclasses import replace

CONTRACT = Path(__file__).resolve().parents[2] / "contracts" / "QUESTION_POCKET.json"
TAUGHT = (Saying(("sous",), ("argent",)), Saying(("bic", "rouge"), ("comment", "ecrire", "cotes"), whole=True))
SCHOOL = replace(SAMPLE, taught=TAUGHT)
PEOPLE = {"toute l’école": frozenset(g.right for g in GUIDES), "caisse": frozenset({"finance.checkout.collect", "finance.cash.open", "finance.cash.close", "finance.cash.expense.create"}), "personne": frozenset()}
SHARED = ("reading", "school", "taught", "offered")          # the same for everybody in this contract
SAID = ("coment ouvrir la quaisse", "coment ouvrir la caise", "commen encaisser un payement", "comment annuler un recu", "comment annuler le paiment", "comment faire l'appel", "apprends-moi à faire l’appel", "je veux apprendre à inscrire un élève",
        "comment inscrire un eleve", "comment fixer les prix", "comment regler larrivee en retard", "comment transférer un enfant", "comment faire du café", "comment", "que peux-tu faire", "aide-moi", "formation",
        "apprends-moi à utiliser edusync", "qu'est-ce qui reste à faire pour mon école ?", "combien d'élèves avons-nous ?", "qui n'a pas payé ?", "fais le point", "comment encaisser les sous", "comment va mon école", "comment ça va à l’école", "bic rouge",
        "Comment créer la 7ème année ?", "comment imprimer les bultins", "COMMENT CLÔTURER LA CAISSE ?", "comment ajouter un professeur", "comment écrire à mes parents un message")


def on_line(text: str, rights: frozenset[str]) -> dict:
    """What the server answers, told by titles."""
    q = understand(text, SCHOOL)
    if not isinstance(q, Question) or q.topic not in (Topic.GUIDE, Topic.LEARN):
        return {"network": True}
    if q.topic is Topic.LEARN:
        return {"list": True}
    guide, offered = find(q.guide, rights)
    if guide and guide.right in rights:
        return {"lesson": guide.title}
    return {"refused": guide.title if guide else None, "offered": [as_question(g) for g in offered]}


def contract() -> dict:
    questions = (*(as_question(g) for g in GUIDES), *(f"coment {g.actions.split()[0]} {g.objects.split()[-1]}" for g in GUIDES), *SAID)
    one = pocket(frozenset(), SCHOOL)
    return {"shared": {k: one[k] for k in SHARED}, "people": {who: {"pocket": {k: v for k, v in pocket(rights, SCHOOL).items() if k not in SHARED}, "cases": [{"question": q, **on_line(q, rights)} for q in dict.fromkeys(questions)]} for who, rights in PEOPLE.items()}}


def written() -> str:
    return json.dumps(contract(), ensure_ascii=False, indent=1, sort_keys=True) + "\n"


def test_the_device_and_the_server_read_the_same_lessons():
    assert CONTRACT.read_text(encoding="utf-8") == written(), "python backend/tests/test_questions_pocket.py"


def test_the_pocket_holds_only_the_lessons_of_the_person_and_no_figure():
    p = pocket(PEOPLE["caisse"])
    assert {i["title"] for i in p["items"]} == {g.title for g in held(PEOPLE["caisse"])} and all("steps" not in o for o in p["others"])
    assert all(not i["answer"]["figures"] for i in p["items"])


if __name__ == "__main__":
    CONTRACT.write_text(written(), encoding="utf-8", newline="\n")
