"""The team of the platform trains the engine (owner, 2026-12-31): a word or a sentence it did not understand is given the meaning
of one it knows. Nothing taught is an answer: it only leads to a question the engine already answers with the figure of the screen.

What reaches the team has no name in it, and says neither the school nor the person."""
from __future__ import annotations

import re
from collections.abc import Collection, Sequence
from dataclasses import dataclass, replace
from functools import cache

from edusync.modules.questions.domain.phrasing import Saying
from edusync.modules.questions.domain.question import Fee, Question, SchoolClass, SchoolWords, Span, Topic, Unclear
from edusync.modules.questions.domain.saying import said
from edusync.modules.questions.domain.training_book import BOOK
from edusync.modules.questions.domain.understanding import _KNOWN, understand
from edusync.modules.questions.domain.vocabulary import IDEA_OF, SHOWN_AS, SILENT, STOPPING, Idea
from edusync.modules.questions.domain.words import distance, sound, tokens
from edusync.shared.domain.errors import RuleViolation

HIDDEN = "•••"
KEPT_DAYS = 90
UNCLEAR, WRONG = "UNCLEAR", "WRONG"
_WORDS_MOST, _UNKNOWN_MOST, _SAID_MOST = 25, 3, 5


def _class(label: str, section: str) -> SchoolClass:
    return SchoolClass(label, label, section, section.title())


# A school with every section: what is taught is tried on it, never on a real one.
SAMPLE = SchoolWords((_class("1re maternelle A", "MATERNELLE"), _class("1re A", "PRIMAIRE"), _class("2e A", "PRIMAIRE"), _class("7e A", "SECONDAIRE"), _class("7e B", "SECONDAIRE"),
                      _class("1re CG A", "SECONDAIRE"),
                      SchoolClass("3e MA A", "3e MA A", "SECONDAIRE", "Secondaire", "Mécanique Automobile", "MA"), SchoolClass("3e MG A", "3e MG A", "SECONDAIRE", "Secondaire", "Mécanique Générale", "MG")),
                     (Fee("m", "Minerval"), Fee("i", "Inscription"), Fee("e", "Frais de l’État", ((1, "1re tranche"), (2, "2e tranche")))))


# ------------------------------------------------------------------------------------------------- what the team may read
def _is_known(w: str) -> bool:
    return w in _KNOWN or w in SILENT or w in STOPPING or bool(re.fullmatch(r"\d{1,2}e", w))


def _names_someone(word: str, names: Collection[str]) -> bool:
    return word in names or any(distance(word, n, 1) <= 1 or sound(word) == sound(n) for n in names if len(n) >= 4 and len(word) >= 4)


def written(words: str) -> str:
    """The words read without accents, shown with them."""
    return " ".join(SHOWN_AS.get(w, w) for w in words.split())


@dataclass(frozen=True, slots=True)
class Heard:
    """A question as the team reads it: the words, without the names and the numbers."""
    words: str
    unknown: tuple[str, ...]
    kind: str = UNCLEAR


def heard(text: str, q: Question | Unclear, names: Collection[str]) -> Heard | None:
    """None: there is nothing to learn from it, or it may say too much. A word typed with a capital inside the sentence is taken
    for a name even when the school has nobody of that name."""
    words = tokens(text)
    if not words or len(words) > _WORDS_MOST:
        return None
    capitals = {t for raw in re.findall(r"\S+", text)[1:] for t in tokens(raw) if re.search(r"(?:^|[^\w])[A-ZÀ-Þ]\w*[a-zà-ÿ]?", raw)}
    of = set(tokens(q.name)) if isinstance(q, Question) else set()
    shown, unknown = [], []
    for w in words:
        if _is_known(w) and w not in of:
            shown.append(w)
        elif w in of or not w.isalpha() or w in capitals or _names_someone(w, names):
            if shown[-1:] != [HIDDEN]:
                shown.append(HIDDEN)
        else:
            shown.append(w)
            unknown.append(w)
    sentence = " ".join(shown)
    if isinstance(q, Question):
        return Heard(sentence, tuple(unknown), WRONG)
    if q.reason not in ("WORDS", "TOPIC") or len(unknown) > _UNKNOWN_MOST or (q.reason == "WORDS" and not unknown and HIDDEN in shown):
        return None
    return Heard(sentence, tuple(dict.fromkeys(unknown)))


# --------------------------------------------------------------------------------------------------------- what it is taught
def lines() -> list[str]:
    return [line.strip() for line in BOOK.splitlines() if line.strip() and not line.startswith("#")]


def plain(q: Question | Unclear) -> Question | Unclear:
    """What the person typed wrong, and « cette année » where only this year is counted, change nothing."""
    if isinstance(q, Unclear):
        return q
    return replace(q, corrected=(), span=None if q.span is Span.YEAR and q.topic in (Topic.DEPARTURES, Topic.HEADCOUNT, Topic.CLASSES) else q.span)


@cache
def _book_read() -> tuple[tuple[str, tuple[str, ...], Question | Unclear], ...]:
    found = []
    for line in lines():
        text = line[2:] if line[:2] in ("= ", "! ") else line
        found.append((text, tuple(tokens(text)), plain(understand(text, SAMPLE))))
    return tuple(found)


def _changes_the_book(saying: Saying) -> str | None:
    """The first sentence of the book that would no longer be read as it is."""
    n, school = len(saying.said), replace(SAMPLE, taught=(saying,))
    for text, words, q in _book_read():
        if any(words[i:i + n] == saying.said for i in range(len(words) - n + 1)) and plain(understand(text, school)) != q:
            return text
    return None


def _refuse(message: str) -> RuleViolation:
    return RuleViolation(message, 422)


def word_lesson(said_text: str, means_text: str) -> Saying:
    """« gosses » means « élèves »; with no meaning, the word changes nothing to the question."""
    words, means = tuple(tokens(said_text)), tuple(tokens(means_text))
    if not words:
        raise _refuse("Écrivez le mot que le moteur ne connaît pas.")
    if len(words) > _SAID_MOST:
        raise _refuse("Apprenez-lui un mot, ou quelques mots au plus. Pour une phrase entière, choisissez « La phrase ».")
    if any(not w.isalpha() for w in words):
        raise _refuse("Un nombre ne s’apprend pas : écrivez seulement des mots.")
    refused = next((w for w in words if w in STOPPING or IDEA_OF.get(w) is Idea.NOT), None)
    if refused:
        raise _refuse(f"« {refused} » change le sens d’une question : le moteur doit continuer à le dire.")
    if all(_is_known(w) for w in words):
        raise _refuse("Le moteur connaît déjà ce mot. Si c’est la phrase entière qui n’est pas comprise, choisissez « La phrase ».")
    unknown = next((w for w in means if not _is_known(w) or w in STOPPING), None)
    if unknown:
        raise _refuse(f"Le moteur ne connaît pas « {unknown} » : expliquez avec un mot qu’il connaît déjà.")
    if any(IDEA_OF.get(w) is Idea.NOT for w in means):
        raise _refuse("Un mot ne peut pas vouloir dire « pas ». Pour cela, choisissez « La phrase ».")
    return _kept(Saying(words, means))


def sentence_lesson(said_text: str, means_text: str) -> Saying:
    """This whole question means that one."""
    words = tuple(tokens(said_text))
    if len(words) < 2 or HIDDEN in said_text:
        raise _refuse("Cette phrase contient un nom ou un nombre caché : apprenez plutôt au moteur le mot qui l’a arrêté.")
    if isinstance(understand(said_text, SAMPLE), Question):
        raise _refuse("Le moteur comprend déjà cette phrase.")
    q = understand(means_text, SAMPLE)
    if not isinstance(q, Question):
        raise _refuse("Le moteur ne comprend pas la question donnée en exemple : choisissez une question à laquelle il répond déjà.")
    if q.topic in (Topic.PUPIL_ACCOUNT, Topic.GUIDE, Topic.LEARN):
        raise _refuse("Choisissez une question sur les chiffres de l’école, sans nom d’élève.")
    return _kept(Saying(words, tuple(tokens(means_text)), whole=True))


def _kept(saying: Saying) -> Saying:
    broken = _changes_the_book(saying)
    if broken:
        raise _refuse(f"Refusé : « {broken} » recevrait alors une autre réponse. Choisissez un autre sens.")
    return saying


@dataclass(frozen=True, slots=True)
class Tried:
    """What the engine would understand now: shown before anything is kept."""
    understood: bool
    question: str | None
    unknown: tuple[str, ...] = ()


def tried(sentence: str, saying: Saying, taught: Sequence[Saying]) -> Tried:
    q = understand(sentence, replace(SAMPLE, taught=(*taught, saying)))
    if isinstance(q, Unclear):
        return Tried(False, None, q.unknown)
    return Tried(True, said(q) or ("La situation d’un élève" if q.topic is Topic.PUPIL_ACCOUNT else "Une leçon"))
