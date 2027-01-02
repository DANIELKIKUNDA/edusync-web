"""« Et en 7e ? », « et le mois passé ? »: the question before, with what this one changes. The rest of it stays as it was asked."""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace

from edusync.modules.questions.domain.question import Question, SchoolWords, Topic, Unclear
from edusync.modules.questions.domain.understanding import _beyond, _in_sections, _place, _read, understand
from edusync.modules.questions.domain.vocabulary import Idea
from edusync.modules.questions.domain.words import tokens
from edusync.modules.questions.domain.phrasing import as_taught, reworded

KEPT = 12                                        # questions remembered at most
LINKS = ("et", "alors", "ensuite")
_LIMITS = {Idea.GIRL, Idea.BOY, Idea.PUPIL, Idea.CLASS, Idea.COUNT, Idea.WHO}
_ALONE = (Topic.GUIDE, Topic.LEARN, Topic.BRIEFING)       # nothing of these can be limited


def in_conversation(text: str, before: Sequence[str], school: SchoolWords) -> tuple[Question | Unclear, bool]:
    """(the question, whether it goes on from the one before)."""
    q = understand(text, school)
    if not before:
        return q, False
    words = reworded(as_taught(tokens(text), school.taught))
    linked = bool(words) and words[0] in LINKS
    if isinstance(q, Question) and not linked:
        return q, False
    previous, _ = in_conversation(before[-1], before[:-1], school)
    if isinstance(previous, Unclear) or previous.topic in _ALONE:
        return q, False
    r = _read(words, school)
    if r.ideas - _LIMITS or r.months or r.stopped or r.no_such_class:
        return q, False
    name = ""
    if r.unknown:
        if previous.topic is not Topic.PUPIL_ACCOUNT or not all(w.isalpha() and len(w) > 2 for w in r.unknown):
            return q, False
        name = " ".join(r.unknown)
    gender = "F" if Idea.GIRL in r.ideas and Idea.BOY not in r.ideas else "M" if Idea.BOY in r.ideas and Idea.GIRL not in r.ideas else None
    classes, place = _in_sections(r, school), _place(r)
    if place and not classes:
        return Unclear((place,), "CLASS"), False
    if not (name or gender or classes or r.month or r.span or r.fee or r.currency or r.ages or r.tranche):
        return q, False
    changed = replace(previous, corrected=tuple(r.corrected), name=name or previous.name, gender=gender or previous.gender, fee=r.fee or previous.fee, currency=r.currency or previous.currency,
                      ages=r.ages or previous.ages, tranche=r.tranche or (None if r.fee or r.month else previous.tranche), classes=classes or previous.classes, place=place or previous.place, rank=None if classes else previous.rank)
    if r.month or r.span:
        changed = replace(changed, month=r.month, span=r.span)
    refused = _beyond(changed, r)
    return (Unclear(refused, "FILTER"), False) if refused else (changed, True)
