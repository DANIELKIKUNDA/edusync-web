"""A question understood, said back in plain words: « Vouliez-vous demander… ? ».

What is said back is read again as the very same question (test): the person who touches it gets the answer to what they read."""
from __future__ import annotations

from collections.abc import Sequence, Set

from edusync.modules.questions.domain.phrasing import as_taught, reworded
from edusync.modules.questions.domain.question import Question, SchoolWords, Span, Topic, Unclear, Wanted
from edusync.modules.questions.domain.rights import may_ask
from edusync.modules.questions.domain.understanding import understand
from edusync.modules.questions.domain.vocabulary import IDEA_OF, MONTH_LABEL, SILENT, Idea
from edusync.modules.questions.domain.who import said as age_said
from edusync.modules.questions.domain.words import tokens

OFFERED = 3
_SPAN = {Span.TODAY: "aujourd’hui", Span.YESTERDAY: "hier", Span.WEEK: "cette semaine", Span.MONTH: "ce mois", Span.YEAR: "cette année", Span.LAST_WEEK: "la semaine passée", Span.LAST_MONTH: "le mois passé"}
_CURRENCY = {"CDF": "en francs", "USD": "en dollars"}
_STAFF = {"ENSEIGNANT": "d’enseignants", "ADMINISTRATIF": "d’administratifs", "OUVRIER": "d’ouvriers"}
_GONE = {"ABANDON": "d’abandons", "TRANSFER": "de transferts", "DEATH": "de décès"}


_RATE_OF = {"ABSENT": "d’absence", "LATE": "de retard", "PRESENT": "de présence", "ABANDON": "d’abandon", "TRANSFER": "de transfert", "DEATH": "de décès"}
_PART = {1: "la 1re tranche", 2: "la 2e tranche", 3: "la 3e tranche", 4: "la 4e tranche"}


def _people(q: Question) -> str:
    return {"F": "de filles", "M": "de garçons"}.get(q.gender or "", "d’élèves")


def _begins(q: Question) -> str | None:
    number, fee = q.wanted is Wanted.NUMBER, f" le {q.fee.label.lower()}" if q.fee else ""
    if q.tranche:
        fee = f" {_PART[q.tranche]}{f' du {q.fee.label.lower()}' if q.fee else ''}"
    if q.topic is Topic.RECOVERY:
        return f"Quel est le taux de recouvrement{f' de{fee}' if fee else ''}"
    if q.topic is Topic.OPTIONS:
        return "Combien d’options" if number else "Quelles options avons-nous"
    if q.topic in (Topic.ABSENCES, Topic.DEPARTURES) and q.wanted is Wanted.RATE:
        return f"Quel est le taux {' et '.join(_RATE_OF[e] for e in q.events)}"
    if q.topic is Topic.HEADCOUNT and q.wanted is Wanted.RATE:
        return f"Quel est le pourcentage {_people(q)}"
    if q.topic is Topic.HEADCOUNT and q.wanted is Wanted.AGE:
        return f"Quel est l’âge des {_people(q).removeprefix('d’').removeprefix('de ')}"
    if q.topic is Topic.UNPAID and (q.gender or q.ages):
        return f"{'Combien ' + _people(q) if number or q.wanted is Wanted.AMOUNT else 'Quels ' + _people(q).removeprefix('d’').removeprefix('de ')} n’ont pas payé{fee}"
    if q.topic is Topic.HEADCOUNT and q.ages and not number:
        return f"Quels {_people(q).removeprefix('d’').removeprefix('de ')}"
    if q.topic is Topic.UNPAID:
        if q.rank:
            return "Quelle classe doit le plus" if q.rank == "CLASS" else "Qui doit le plus"
        return "Combien reste-t-il à payer" if q.wanted is Wanted.AMOUNT else f"Combien d’élèves n’ont pas payé{fee}" if number else f"Qui n’a pas payé{fee}"
    if q.topic is Topic.IN_ORDER:
        return "Combien d’élèves sont en ordre" if number else "Qui est en ordre"
    if q.topic is Topic.HEADCOUNT:
        return f"Quelle classe a le plus {_people(q)}" if q.rank else f"Combien {_people(q)}"
    if q.topic is Topic.DEPARTURES:
        return f"Combien {' et '.join(_GONE[e] for e in q.events)}"
    if q.topic is Topic.ABSENCES:
        what = {("ABSENT",): "absent", ("LATE",): "en retard"}.get(q.events)
        return None if what is None else f"Combien d’élèves sont {what}{'s' if what == 'absent' else ''}" if number else f"Qui est {what}"
    return {Topic.RECEIVED: "Combien avons-nous encaissé", Topic.SPENT: "Combien avons-nous dépensé", Topic.ENROLLED: f"Combien {_people(q)} inscrits", Topic.CLASSES: "Combien de classes",
            Topic.STAFF: f"Combien {_STAFF.get(q.staff or '', 'd’agents')}", Topic.STOCK: "Quels stocks sont faibles", Topic.BRIEFING: "Fais le point",
            Topic.SETUP: "Qu’est-ce qui reste à faire pour mon école"}.get(q.topic)


def said(q: Question) -> str | None:
    """None: no simple sentence says it (a named pupil, a lesson)."""
    begins = _begins(q)
    if begins is None:
        return None
    where = f"{'au' if q.place.startswith(('primaire', 'secondaire')) else 'en'} {q.place}" if q.place else ""
    when = f"en {MONTH_LABEL[q.month]}" if q.month else _SPAN.get(q.span, "") if q.span else ""
    age = f"de {age_said(q.ages).removeprefix('de ')}" if q.ages else ""
    text = " ".join(x for x in (begins, age, where, when, _CURRENCY.get(q.currency or "", "")) if x)
    return text if q.topic is Topic.BRIEFING else f"{text} ?"


def _same(a: Question | Unclear, b: Question) -> bool:
    return isinstance(a, Question) and (a.ages, a.tranche, a.topic, a.wanted, a.classes, a.month, a.fee, a.span, a.gender, a.events, a.currency, a.rank, a.staff) == \
        (b.ages, b.tranche, b.topic, b.wanted, b.classes, b.month, b.fee, b.span, b.gender, b.events, b.currency, b.rank, b.staff)


def meant(text: str, unclear: Unclear, school: SchoolWords, permissions: Set[str]) -> tuple[str, ...]:
    """The nearest questions the engine can answer: this one, without the words that stopped it. Never answered at once: the person
    reads them and chooses. A « pas » is never the word left out."""
    words = reworded(as_taught(tokens(text), school.taught))
    heavy = [i for i, w in enumerate(words) if w not in SILENT and IDEA_OF.get(w) is not Idea.NOT]
    unknown = {t for u in unclear.unknown for t in tokens(u)} if unclear.reason in ("WORDS", "CLASS") else set()
    tries: list[Sequence[str]] = [[w for w in words if w not in unknown]] if unknown else []
    tries += [[w for w in t if w is not None] for base in (tries[:1] or [words]) for t in ([None if i == j else w for i, w in enumerate(base)] for j in range(len(base)) if base is not words or j in heavy)]
    out: list[str] = []
    for t in tries:
        q = understand(" ".join(t), school)
        if not isinstance(q, Question) or q.topic in (Topic.PUPIL_ACCOUNT, Topic.GUIDE, Topic.LEARN) or not may_ask(q.topic, permissions):
            continue
        sentence = said(q)
        if sentence and sentence not in out and _same(understand(sentence, school), q) and ("pas" in t) == ("pas" in words):
            out.append(sentence)
    return tuple(out[:OFFERED])
