"""The question engine reads what schools type, mistakes included, and never guesses (owner, 2026-12-30)."""
import pytest

from edusync.modules.questions.domain.question import Fee, Question, SchoolClass, SchoolWords, Span, Topic, Unclear, Wanted
from edusync.modules.questions.domain.understanding import understand
from edusync.modules.questions.domain.words import nearest, tokens

C = lambda label, section: SchoolClass(label, label, section, section.title())  # noqa: E731
SCHOOL = SchoolWords(
    classes=(C("1re A", "PRIMAIRE"), C("2e A", "PRIMAIRE"), C("7e A", "SECONDAIRE"), C("7e B", "SECONDAIRE"), C("1re CG A", "SECONDAIRE"), C("1re CG B", "SECONDAIRE")),
    fees=(Fee("m", "Minerval"), Fee("p", "Frais de pratique"), Fee("i", "Inscription")))
ask = lambda text: understand(text, SCHOOL)  # noqa: E731
labels = lambda q: [c.label for c in q.classes]  # noqa: E731


@pytest.mark.parametrize("text", [
    "Combien d'élèves n'ont pas encore payé septembre ?", "combien delev nont pas payé septembre", "konbien d'eleves non pas paye septanbre",
    "COMBIEN D’ÉLÈVES N’ONT PAS PAYE SEPTEMBRE", "combien d'enfants ne sont pas en ordre en septembre", "nombre d'élèves en retard de paiement septembre"])
def test_the_same_question_typed_in_several_ways(text):
    q = ask(text)
    assert isinstance(q, Question), q
    assert (q.topic, q.wanted, q.month) == (Topic.UNPAID, Wanted.NUMBER, 9)


@pytest.mark.parametrize("text,topic,wanted", [
    ("Qui n'a pas payé ?", Topic.UNPAID, Wanted.LIST), ("Montre les dettes de la 7e", Topic.UNPAID, Wanted.LIST),
    ("Combien reste-t-il à payer ?", Topic.UNPAID, Wanted.AMOUNT), ("Combien d'élèves sont en ordre ?", Topic.IN_ORDER, Wanted.NUMBER),
    ("Qui a payé octobre ?", Topic.IN_ORDER, Wanted.LIST), ("Combien est entré aujourd'hui ?", Topic.RECEIVED, Wanted.AMOUNT),
    ("Combien avons-nous dépensé ce mois ?", Topic.SPENT, Wanted.AMOUNT), ("Combien d'élèves avons-nous ?", Topic.HEADCOUNT, Wanted.NUMBER),
    ("Combien de classes ?", Topic.CLASSES, Wanted.NUMBER), ("Combien d'abandons cette année ?", Topic.DEPARTURES, Wanted.NUMBER),
    ("Qui est absent aujourd'hui ?", Topic.ABSENCES, Wanted.LIST), ("Combien de retards aujourd'hui", Topic.ABSENCES, Wanted.NUMBER)])
def test_what_the_question_is_about(text, topic, wanted):
    q = ask(text)
    assert isinstance(q, Question), q
    assert (q.topic, q.wanted) == (topic, wanted)


def test_a_level_means_all_its_classes_and_a_letter_only_one():
    assert labels(ask("dettes de la 7ème")) == ["7e A", "7e B"]
    assert labels(ask("qui n'a pas payé en 7e B")) == ["7e B"]
    assert labels(ask("combien d'élèves en 1ère primaire")) == ["1re A"]
    assert labels(ask("combien d'élèves en 1re CG")) == ["1re CG A", "1re CG B"]
    assert labels(ask("combien de filles au primaire")) == ["1re A", "2e A"] and ask("combien de filles au primaire").gender == "F"


def test_the_fees_of_the_school_are_recognised():
    q = ask("Combien d'élèves n'ont pas payé le minerval d'octobre ?")
    assert (q.fee.label, q.month) == ("Minerval", 10)
    assert ask("qui n'a pas payé les frais de pratique").fee.label == "Frais de pratique"


def test_periods():
    assert ask("combien est entré cette semaine").span is Span.WEEK and ask("combien est entré ce mois").span is Span.MONTH
    assert ask("combien est entré hier").span is Span.YESTERDAY


def test_one_pupil():
    q = ask("Combien doit Kabongo Amani ?")
    assert (q.topic, q.name) == (Topic.PUPIL_ACCOUNT, "kabongo amani")


@pytest.mark.parametrize("text,unknown", [("Combien d'élèves n'ont pas payé le transport ?", "transport"), ("combien d'élèves à la cantine", "cantine")])
def test_an_unknown_word_stops_the_engine_instead_of_being_forgotten(text, unknown):
    assert ask(text) == Unclear((unknown,), "WORDS")


def test_a_class_that_does_not_exist_is_said():
    assert ask("combien d'élèves en 9e") == Unclear(("9e",), "CLASS")


def test_nothing_understood():
    for text in ("", "bonjour", "???", "merci"):
        assert ask(text) == Unclear()


def test_how_to():
    q = ask("Comment annuler un reçu ?")
    assert (q.topic, q.guide) == (Topic.GUIDE, ("annuler", "recu"))


def test_a_correction_is_kept_to_be_shown():
    assert ("septanbre", "septembre") in ask("qui n'a pas payé septanbre").corrected


def test_words():
    assert tokens("Qu’est-ce que la 7ème A doit ?") == ["est", "ce", "que", "la", "7e", "a", "doit"]
    assert nearest("elev", ("eleve", "ecole")) == "eleve" and nearest("abc", ("abcd",)) is None
    assert nearest("transport", ("transfert",)) is None and nearest("marc", ("mars",)) is None      # never a guess


@pytest.mark.parametrize("text", [
    "combien d'élèves n'ont pas payé depuis septembre", "combien d'élèves n'ont jamais payé", "qui n'a pas payé septembre et octobre",
    "combien reste en caisse", "combien dans la caisse aujourd'hui", "combien d'élèves n'ont pas payé sauf la 7e",
    "combien d'élèves ont payé aujourd'hui", "combien de filles n'ont pas payé", "combien est entré en 7e", "qui n'est pas absent aujourd'hui",
    "quelle section doit le plus", "combien d'élèves par section", "combien d'élèves ont payé le mois dernier", "compare les présences", "combien d'élèves en maternelle", "combien d'élèves n'ont pas de reste à payer"])
def test_a_question_it_cannot_answer_exactly_is_refused(text):
    """Each of these once had a true figure for ANOTHER question within reach."""
    assert isinstance(ask(text), Unclear), ask(text)


def test_no_debt_means_in_order():
    assert ask("combien d'élèves n'ont pas de dettes").topic is Topic.IN_ORDER


def test_this_month_and_the_named_pupil():
    assert ask("qui n'a pas payé ce mois").span is Span.MONTH and ask("combien est entré au mois d'octobre").month == 10
    assert ask("combien doit l'élève Kabongo").name == "kabongo" and ask("combien est entré depuis la rentrée").span is Span.YEAR
    assert ask("combien d'élèves par classe").topic is Topic.HEADCOUNT
