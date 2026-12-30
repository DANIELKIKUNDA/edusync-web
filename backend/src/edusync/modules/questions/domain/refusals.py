"""What the engine says when it does not answer. It says why, and never gives a figure."""
from __future__ import annotations

from edusync.modules.questions.domain.answer import TOPIC_LABEL, Answer, Row
from edusync.modules.questions.domain.guides import Guide
from edusync.modules.questions.domain.question import Question, Topic, Unclear
from edusync.modules.questions.domain.vocabulary import MONTH_LABEL


def not_clear(u: Unclear) -> Answer:
    words = ", ".join(f"« {w} »" for w in u.unknown)
    text = {"WORDS": f"Je ne connais pas encore {words}. Pour ne pas vous donner un faux chiffre, je préfère ne pas répondre.",
            "CLASS": f"Je ne trouve pas {words} parmi les classes que vous suivez.",
            "FILTER": f"Je ne sais pas encore répondre à cette question en tenant compte de ceci : {', '.join(u.unknown)}."}
    return Answer(text.get(u.reason, "Je n’ai pas compris la question."), understood=False)


def not_allowed(topic: Topic) -> Answer:
    return Answer(f"Votre compte ne donne pas accès à ces informations : {TOPIC_LABEL[topic]}.", notes=("Demandez à l’administrateur de votre école si vous en avez besoin.",), understood=False)


def beyond_scope(q: Question) -> Answer:
    return Answer(f"{TOPIC_LABEL[q.topic][:1].upper()}{TOPIC_LABEL[q.topic][1:]} : « {q.place} » n’est pas dans les classes que vous suivez.", understood=False)


def no_period(q: Question) -> Answer:
    month = MONTH_LABEL.get(q.month or 0, "ce mois")
    return Answer(f"Je n’ai rien pour {month} dans cette année scolaire{f', pour « {q.fee.label} »' if q.fee else ''}.", understood=False)


def no_year() -> Answer:
    return Answer("Votre école n’a pas encore d’année scolaire.", understood=False)


def steps(guide: Guide) -> Answer:
    return Answer(guide.title, rows=tuple(Row(s) for s in guide.steps), total_rows=len(guide.steps), screen=guide.screen)


def no_guide(guide: Guide | None) -> Answer:
    if guide:
        return Answer(f"{guide.title} : votre compte n’a pas ce droit. Demandez à l’administrateur de votre école.", understood=False)
    return Answer("Je n’ai pas encore d’explication pour cela. Voici ce que je peux vous expliquer.", understood=False)
