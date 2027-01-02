"""What the engine says when it does not answer. It says why, and never gives a figure."""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from edusync.modules.questions.domain.answer import SHOWN, TOPIC_LABEL, TRANCHE_SAID, Answer, Row, Screen
from edusync.modules.questions.domain.guides import Guide
from edusync.modules.questions.domain.places import Found
from edusync.modules.questions.domain.question import Fee, Question, Topic, Unclear
from edusync.modules.questions.domain.vocabulary import MONTH_LABEL


def not_clear(u: Unclear, *, offered: bool = False) -> Answer:
    words = ", ".join(f"« {w} »" for w in u.unknown)
    text = {"WORDS": f"Je ne connais pas encore {words}. Je ne veux pas vous donner un faux chiffre.",
            "CLASS": f"Je ne trouve pas {words} parmi les classes que vous suivez.",
            "FILTER": f"Je ne sais pas encore répondre à cette question en tenant compte de ceci : {', '.join(u.unknown)}."}
    said = text.get(u.reason, "Je n’ai pas compris la question.")
    return Answer(said, notes=("Vouliez-vous demander ceci ? Touchez la bonne question.",) if offered else (), understood=False)


def not_allowed(topic: Topic) -> Answer:
    return Answer(f"Votre compte ne donne pas accès à ces informations : {TOPIC_LABEL[topic]}.", notes=("Demandez à l’administrateur de votre école si vous en avez besoin.",), understood=False)


def beyond_scope(q: Question) -> Answer:
    return Answer(f"{TOPIC_LABEL[q.topic][:1].upper()}{TOPIC_LABEL[q.topic][1:]} : « {q.place} » n’est pas dans les classes que vous suivez.", understood=False)


def no_period(q: Question) -> Answer:
    month = MONTH_LABEL.get(q.month or 0, "ce mois")
    return Answer(f"Je n’ai rien pour {month} dans cette année scolaire{f', pour « {q.fee.label} »' if q.fee else ''}.", understood=False)


def which_fee(fees: Sequence[Fee], tranche: int) -> Answer:
    """« La première tranche » of what? Said with the fees of the school that are paid in parts."""
    if not fees:
        return Answer("Aucun frais de votre école ne se paie par tranches.", understood=False)
    return Answer("La tranche de quel frais ? Écrivez aussi son nom.", rows=tuple(Row(f.label) for f in fees), total_rows=len(fees), understood=False)


def no_tranche(q: Question) -> Answer:
    return Answer(f"« {q.fee.label if q.fee else ''} » n’a pas de {TRANCHE_SAID.get(q.tranche or 0, 'tranche')} dans votre école.", understood=False)


def no_year() -> Answer:
    return Answer("Votre école n’a pas encore d’année scolaire.", understood=False)


def steps(guide: Guide) -> Answer:
    notes = tuple(n for n in (f"Avant : {guide.first}" if guide.first else "", f"Pourquoi : {guide.why}" if guide.why else "") if n)
    return Answer(guide.title, rows=tuple(Row(s) for s in guide.steps), total_rows=len(guide.steps), notes=notes, screen=guide.screen, lesson=True)


def as_question(guide: Guide) -> str:
    return f"Comment {guide.title[:1].lower()}{guide.title[1:]} ?"


def setup(items: Sequence[tuple[str, str, str, str]]) -> Answer:
    """« Qu’est-ce qui reste à faire ? »: the very steps and states of « Mise en service » (code, label, state, detail)."""
    left = [i for i in items if i[2] in ("TO_COMPLETE", "TO_CONFIRM")]
    screen = Screen("SETTINGS", "Ouvrir les paramètres")
    if not left:
        return Answer("L’essentiel est prêt : votre école peut travailler.", screen=screen)
    n = len(left)
    return Answer(f"Il reste {n} étape{'s' if n > 1 else ''} pour votre école. Commencez par : {left[0][1]}.", rows=tuple(Row(label, detail, "À compléter" if state == "TO_COMPLETE" else "À vérifier") for _, label, state, detail in left),
                  total_rows=n, screen=screen)


def lessons(guides: Sequence[Guide]) -> Answer:
    if not guides:
        return Answer("Je n’ai pas encore de leçon pour votre travail.", understood=False)
    n = len(guides)
    return Answer(f"Vous avez {n} leçon{'s' if n > 1 else ''} pour votre travail. Je vous montre chaque geste sur le vrai écran.", screen=Screen("LESSONS", "Voir mes leçons"))


def which_pupil(name: str, found: Sequence[Mapping[str, Any]]) -> Answer:
    rows = tuple(Row(p["name"], p["class_label"] or "") for p in found)
    return Answer(f"{len(rows)} élèves portent le nom « {name.title()} ». Écrivez aussi son prénom ou son postnom.", rows=rows[:SHOWN], total_rows=len(rows), understood=False)


def go_there(mine: Sequence[Found], *, asked_a_number: bool) -> Answer:
    """No figure: the screen where the person will find it or do it."""
    first = mine[0]
    others = tuple(Row(f.name, "ouvrez " + f.place.path) for f in mine[1:] if f.place != first.place)[:4]
    notes = ("Je ne sais pas encore donner ce chiffre moi-même. Vous le trouverez dans cet écran.",) if asked_a_number else ()
    return Answer(f"« {first.name} » : ouvrez {first.place.path}.", rows=others, total_rows=len(others), notes=notes, screen=Screen(first.place.key, "Ouvrir cet écran"))


def not_yours(found: Found) -> Answer:
    return Answer(f"« {found.name} » : votre compte n’a pas ce droit.", notes=("Demandez à l’administrateur de votre école si vous en avez besoin.",), understood=False)


def no_guide(guide: Guide | None) -> Answer:
    if guide:
        return Answer(f"{guide.title} : votre compte n’a pas ce droit. Demandez à l’administrateur de votre école.", understood=False)
    return Answer("Je n’ai pas encore d’explication pour cela. Voici ce que je peux vous expliquer.", understood=False)
