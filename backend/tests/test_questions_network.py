"""Questions about several schools at once (owner, 02/01/2027): the same words as in a school, added up, and never a school too many."""
from __future__ import annotations

from datetime import date

import pytest

from edusync.modules.questions.application.network import AskNetworkHandler
from edusync.modules.questions.domain.network import NetworkQuestion, School, understand_network
from edusync.modules.questions.domain.question import SchoolClass, Topic, Unclear
from edusync.modules.questions.ports.network import AgeCount, Count, Dues

_G = lambda section, level, option="", code="": SchoolClass(f"{section}|{level}|{option}", level, section, section.title(), option, code)      # noqa: E731
P1, P6, S7, MA, CG = _G("PRIMAIRE", "1re primaire"), _G("PRIMAIRE", "6e primaire"), _G("SECONDAIRE", "7e"), _G("SECONDAIRE", "3e humanités", "Mécanique Automobile", "MA"), _G("SECONDAIRE", "3e humanités", "Commerciale et Gestion", "CG")
A = School("a", "Lycée Mapendo", ("Lubumbashi", "Kampemba", "Haut-Katanga", "Haut-Katanga 1"), True, (P1, S7, MA))
B = School("b", "Complexe Scolaire Excellencia", ("Lubumbashi", "Katuba", "Haut-Katanga", "Haut-Katanga 1"), True, (P6, CG))
C = School("c", "Collège Riziki", ("Likasi", "", "Haut-Katanga", "Haut-Katanga 2"), True, (S7, MA))
COUNTS = {"a": [Count(P1.id, 2, 40, 35, 75, 80, 4, 1), Count(S7.id, 1, 20, 30, 50, 50), Count(MA.id, 1, 2, 28, 30, 31, 1)], "b": [Count(P6.id, 1, 22, 20, 42, 42), Count(CG.id, 1, 15, 5, 20, 20)],
          "c": [Count(S7.id, 2, 30, 31, 61, 70, 9), Count(MA.id, 1, 0, 15, 15, 15)]}
AGES = {"a": [AgeCount(P1.id, "F", 6, 40), AgeCount(P1.id, "M", 9, 30), AgeCount(P1.id, "M", None, 5), AgeCount(MA.id, "M", 17, 30)], "b": [AgeCount(P6.id, "F", 10, 22)], "c": [AgeCount(S7.id, "M", 13, 31)]}


class Reads:
    name = "Coordination"

    def __init__(self, *opened, schools=(A, B, C), missing=()):
        self.opened, self.all, self.lost = opened, schools, missing

    def today(self): return date(2027, 1, 2)
    def sayings(self): return ()
    def schools(self): return self.all
    def missing(self): return self.lost
    def sees(self, subject): return subject in self.opened
    def counts(self, school_id): return COUNTS[school_id]
    def ages(self, schools): return {i: AGES[i] for i in schools}
    def dues(self, schools): return {i: [Dues("CDF", "1000000", v, {"today": "5000", "week": "9000", "month": "20000", "year": v})] for i, v in (("a", "600000"), ("b", "900000")) if i in schools}


def ask(text, *opened, **more):
    return AskNetworkHandler(Reads(*(opened or ("MOVEMENTS", "MONEY")), **more)).ask(text)[0]


@pytest.mark.parametrize("text, sentence, schools", [
    ("Combien d'écoles de Lubumbashi organisent l'option mécanique auto ?", "1 école (Lubumbashi) organise Mécanique Automobile.", ["Lycée Mapendo"]),
    ("combien d'écoles organisent la mécanique auto", "2 écoles organisent Mécanique Automobile.", ["Collège Riziki", "Lycée Mapendo"]),
    ("quelles écoles ont le primaire", "2 écoles organisent le primaire.", ["Complexe Scolaire Excellencia", "Lycée Mapendo"]),
    ("quelles écoles ont la maternelle", "Aucune école n’organise la maternelle.", []),
    ("combien d'écoles à Likasi", "1 école (Likasi).", ["Collège Riziki"]), ("liste des écoles", "3 écoles.", ["Collège Riziki", "Complexe Scolaire Excellencia", "Lycée Mapendo"]),
    ("Combien d'élèves de ma province éducationnelle ont moins de 10 ans ?", "70 élèves ont 9 ans et moins, dans 1 école.", ["Lycée Mapendo"]),
    ("combien de filles ont 10 ans à Lubumbashi", "22 filles (Lubumbashi) ont 10 ans, dans 1 école.", ["Complexe Scolaire Excellencia"]),
    ("il y a combien de filles", "129 filles, dans 3 écoles.", ["Lycée Mapendo", "Complexe Scolaire Excellencia", "Collège Riziki"]),
    ("combien d'élèves en 7e à Likasi", "61 élèves en 7e (Likasi).", ["Collège Riziki"]), ("combien d'élèves au lycée Mapendo", "155 élèves (Lycée Mapendo).", ["Lycée Mapendo"]),
    ("quelle école a le plus d'élèves", "Lycée Mapendo a le plus d’élèves : 155.", ["Lycée Mapendo", "Collège Riziki", "Complexe Scolaire Excellencia"]),
    ("quelle école a le moins de filles", "Collège Riziki a le moins de filles : 30.", ["Collège Riziki", "Complexe Scolaire Excellencia", "Lycée Mapendo"]),
    ("quelle école a le plus d'abandons", "Collège Riziki a le plus d’abandons : 9.", ["Collège Riziki", "Lycée Mapendo"]),
    ("combien est entré ce mois", "Vos écoles ont encaissé 40 000 FC ce mois.", ["Lycée Mapendo", "Complexe Scolaire Excellencia"]),
    ("combien d'élèves par école", "293 élèves, dans 3 écoles.", ["Lycée Mapendo", "Collège Riziki", "Complexe Scolaire Excellencia"])])
def test_the_figure_then_school_by_school(text, sentence, schools):
    a = ask(text)
    assert a.understood and (a.sentence.replace("\u00a0", " "), [r.title for r in a.rows]) == (sentence, schools), a


def test_rates_ages_and_options():
    assert "44 %" in ask("quel est le pourcentage de filles").sentence.replace("\u00a0", " ")
    assert ask("quelle école a le meilleur taux de recouvrement").sentence.startswith("Complexe Scolaire Excellencia a le taux de recouvrement le plus élevé")
    assert ask("quelle école a le plus faible taux de recouvrement").sentence.startswith("Lycée Mapendo")
    assert "75 %" in ask("quel est le taux de recouvrement").sentence.replace("\u00a0", " ") and "1 école sans chiffres d’argent" in ask("quel est le taux de recouvrement").notes[0]
    assert [r.value for r in ask("quelles options sont organisées").rows] == ["20 élèves", "45 élèves"]
    assert "de 6 à 17 ans" in ask("quel est l'âge moyen des élèves").sentence and "5 élèves" in ask("quel est l'âge moyen des élèves").notes[0]


@pytest.mark.parametrize("text", ["combien d'écoles ont une piscine", "combien doit Kabongo Amani", "combien d'élèves ont payé septembre", "qui est absent aujourd'hui", "combien d'élèves à Kinshasa", "combien d'écoles sans primaire",
                                  "combien d'élèves ont 10 ou 15 ans", "combien d'élèves en 9e", "combien de décès", "bonjour", "combien d'élèves en septembre", "taux de recouvrement de septembre"])
def test_what_it_cannot_answer_gets_no_figure(text):
    a = ask(text)
    assert not a.understood and not a.figures and not a.rows, a


def test_the_policy_of_the_organisation_decides():
    for text in ("quel est le taux de recouvrement", "combien est entré ce mois"):
        a = ask(text, "MOVEMENTS")
        assert not a.understood and "FC" not in a.sentence
    assert not ask("combien d'abandons", "NOTHING").understood and ask("combien d'élèves", "NOTHING").understood


def test_a_school_not_read_is_named_never_counted_as_zero():
    a = ask("combien d'élèves", missing=(("Collège Riziki", "Chiffres illisibles pour le moment"),))
    assert "Collège Riziki n’est pas comptée" in a.notes[0]
    assert ask("combien d'élèves", schools=()).sentence == "Aucune école n’est encore rattachée."


def test_a_level_an_option_and_a_place_together():
    q = understand_network("combien de garçons en mécanique à Lubumbashi", (A, B, C))
    assert isinstance(q, NetworkQuestion) and q.question.topic is Topic.HEADCOUNT and q.question.gender == "M" and [s.id for s in q.schools] == ["a", "b"] and q.question.place == "Mécanique Automobile"
    assert isinstance(understand_network("combien d'élèves en mécanique générale", (A, B, C)), Unclear)
