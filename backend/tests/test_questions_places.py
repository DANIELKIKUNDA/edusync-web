"""Every right is a question (owner, 2026-12-30: « chaque route, périmètre, permission peut constituer automatiquement une question »)."""
import json
import re
from datetime import date
from pathlib import Path

import pytest

from edusync.modules.questions.application.queries import AskHandler
from edusync.modules.questions.domain.places import _MORE, PLACES, find_places, place_of
from edusync.modules.questions.domain.question import Question, SchoolClass, SchoolWords, Topic, Unclear
from edusync.modules.questions.domain.right_names import RIGHT_NAMES
from edusync.modules.questions.domain.understanding import understand
from edusync.modules.questions.domain.words import tokens

ROOT = Path(__file__).resolve().parents[2]
EVERY = frozenset(RIGHT_NAMES)
SCHOOL = SchoolWords(classes=(SchoolClass("7", "7e A", "SECONDAIRE", "Secondaire"),))


def test_every_right_of_a_school_has_its_name_and_its_screen():
    """A new right without its question is refused here."""
    registry = json.loads((ROOT / "contracts/CAPABILITY_REGISTRY.json").read_text(encoding="utf-8"))
    names = {c["code"]: c["label"].replace("'", "’") for c in registry["capabilities"] if c["lifecycle"] == "ACTIVE" and not c["code"].startswith("platform.")}
    assert names == RIGHT_NAMES
    assert not [r for r in RIGHT_NAMES if place_of(r) is None]
    assert all(right in RIGHT_NAMES for right, _, _ in _MORE)


def test_the_name_of_every_right_finds_its_own_screen():
    lost = []
    for right, name in RIGHT_NAMES.items():
        mine, _ = find_places(tokens(name), {right})
        if not mine or mine[0].place != place_of(right):
            lost.append(name)
    assert lost == []


def test_the_application_knows_how_to_open_every_screen():
    source = (ROOT / "frontend/src/questions.ts").read_text(encoding="utf-8")
    known = set(re.findall(r"\b([A-Z_]{3,}):", source)) | {m.upper() for m in re.findall(r"'([a-z]+)'", source.split("const MODULES")[1].split("]")[0])}
    assert {p.key for p in PLACES.values()} | {p.key for _, _, p in _MORE} <= known


@pytest.mark.parametrize("text,key", [
    ("où sont les stocks faibles ?", "STEWARDSHIP"), ("ouvre les bulletins", "BULLETINS"), ("Comment ajouter un agent ?", "PERSONNEL"), ("comment créer un utilisateur", "ACCESS"),
    ("comment modifier un tarif", "SETTINGS"), ("où voir le journal de caisse", "CASH"), ("comment envoyer un communiqué", "COMMUNICATIONS"), ("télécharger la liste des élèves", "STUDENTS"),
    ("comment réinitialiser le mot de passe", "ACCESS"), ("comment faire une réduction", "CONTROLS"), ("où sont les cotes", "MINE"), ("ouvre le palmarès", "HONOURS")])
def test_the_screen_a_question_is_about(text, key):
    assert find_places(tokens(text), EVERY)[0][0].place.key == key


@pytest.mark.parametrize("text", ["qui n'a pas payé le transport", "combien reste en caisse", "ouvre la bibliothèque", "quel est mon salaire", "bonjour", "montre", "élèves sauf la 7e"])
def test_a_word_nobody_explains_gets_no_screen(text):
    assert find_places(tokens(text), EVERY) == ((), ())


class Reads:
    """A school with two pupils called Kasongo."""
    def sayings(self):
        return ()

    def today(self): return date(2026, 12, 30)
    def year(self): return date(2026, 9, 1), date(2027, 6, 30)
    def classes(self, right): return SCHOOL.classes
    def whole_school(self, right): return True
    def fees(self): return ()
    def due(self, *a): return {"classes": [], "unpaid": []}

    def pupils(self, word):
        return [{"student_id": i, "enrollment_id": i, "class_label": "7e A", "name": n} for i, n in (("1", "KASONGO MWAMBA Alice"), ("2", "KASONGO ILUNGA Jean")) if word in n.lower()]

    def charges(self, student_id):
        line = lambda name, net, paid, due, cur="CDF": {"fee_name": name, "currency": cur, "net_amount": net, "paid": paid, "balance": str(int(net) - int(paid)), "due_date": due}   # noqa: E731
        return [line("Inscription", "5000", "5000", None), line("Septembre", "20000", "20000", date(2026, 9, 30)), line("Octobre", "20000", "20000", date(2026, 10, 31)),
                line("Octobre", "10", "0", date(2026, 10, 31), "USD"), line("Novembre", "20000", "5000", date(2026, 11, 30)), line("Décembre", "20000", "0", date(2026, 12, 15)),
                line("Janvier", "20000", "0", date(2027, 1, 31)), line("Février", "0", "0", date(2027, 2, 28))]


ask = lambda text, rights=EVERY: AskHandler(Reads(), rights).ask(text)[0]  # noqa: E731


@pytest.mark.parametrize("text", ["Combien de mois Alice Kasongo a déjà payé ?", "quels mois Kasongo Alice n'a pas payés", "Situation financière de Kasongo Mwamba"])
def test_the_months_of_one_pupil(text):
    a = ask(text)
    assert a.sentence == "KASONGO MWAMBA Alice (7e A) a payé 1 mois\u00a0: septembre."          # October also has 10 USD left: not paid
    assert [(r.title, r.detail) for r in a.rows] == [("Septembre", "Payé"), ("Octobre", "Payé en partie"), ("Novembre", "Payé en partie"), ("Décembre", "Pas payé"),
                                                     ("Janvier", "Pas encore dû"), ("Février", "Rien à payer")]
    assert a.notes == ("Payé en partie\u00a0: octobre et novembre.", "À payer maintenant\u00a0: octobre, novembre et décembre.")
    assert (a.screen.key, a.screen.student_id) == ("STUDENT", "1") and a.rows[1].value == "Reste 10 USD"


def test_what_a_pupil_owes_comes_first_then_the_months():
    a = ask("combien doit Kasongo Alice")
    assert "en ordre" in a.sentence and len(a.rows) == 6


def test_two_pupils_of_the_same_name_are_never_mixed():
    a = ask("combien de mois Kasongo a déjà payé")
    assert not a.understood and a.total_rows == 2 and not a.figures


def test_the_months_need_the_right_to_see_the_record():
    a = ask("combien de mois Alice Kasongo a payé", EVERY - {"students.account.read"})
    assert "mois" not in a.sentence and not a.rows


def test_months_of_no_named_pupil_are_not_this_month():
    q = understand("combien de mois les élèves ont payé", SCHOOL)
    assert isinstance(q, Unclear) and q.reason == "FILTER"
    assert understand("qui n'a pas payé ce mois", SCHOOL).span == "MONTH"
    assert isinstance(q := understand("combien de mois Kasongo a payé", SCHOOL), Question) and (q.topic, q.name, q.span) == (Topic.PUPIL_ACCOUNT, "kasongo", None)


def test_the_guides_come_before_the_screens_and_a_right_not_held_is_said():
    assert ask("comment ouvrir la caisse").total_rows == 3
    a = ask("comment ajouter un agent")
    assert a.lesson and "Personnel" in a.rows[0].title and "Nouvel agent" in a.rows[1].title
    a = ask("comment ajouter un agent", frozenset({"students.read"}))
    assert not a.understood and "n’a pas ce droit" in a.sentence and a.screen is None


def test_a_number_the_engine_does_not_know_is_never_invented():
    a = ask("combien de biens durables")
    assert a.screen.key == "STEWARDSHIP" and not a.figures and "ne sais pas encore" in a.notes[0]
