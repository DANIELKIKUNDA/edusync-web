"""What a device must know to answer with the figures it keeps (owner, 01/01/2027): the school year, what this person may ask, and in which
classes. No figure is in it: the device reads them in the copies of the screens, under the same rights, and the server decided them all."""
from __future__ import annotations

from collections.abc import Callable, Sequence, Set
from datetime import date
from typing import Any

from edusync.modules.questions.domain.answer import TOPIC_LABEL
from edusync.modules.questions.domain.guides import held
from edusync.modules.questions.domain.question import SchoolClass, Topic
from edusync.modules.questions.domain.refusals import as_question
from edusync.modules.questions.domain.rights import ACCOUNT, CALLS, IN_BRIEFING, PUPILS, SCOPE, STAFF, examples, may_ask, next_questions
from edusync.modules.questions.domain.setup_guides import LESSON_OF


def kept_figures(permissions: Set[str], *, year: tuple[str, date, date] | None, classes: Callable[[str], Sequence[SchoolClass]], whole_school: Callable[[str], bool]) -> dict[str, Any]:
    may = [t for t in Topic if t not in (Topic.GUIDE, Topic.LEARN) and may_ask(t, permissions)]
    limits = {**SCOPE, Topic.STAFF: STAFF, Topic.ABSENCES: CALLS}
    titles = {g.title: as_question(g) for g in held(permissions)}
    return {"year": {"id": year[0], "start": year[1].isoformat(), "end": year[2].isoformat()} if year else None,
            "may": [str(t) for t in may], "label": {str(t): label for t, label in TOPIC_LABEL.items()}, "briefing": [str(t) for t in IN_BRIEFING if t in may],
            "scope": {str(t): {"whole": limits[t] in permissions and whole_school(limits[t]), "classes": [c.id for c in classes(limits[t])] if t in SCOPE else []} for t in may if t in limits},
            "named": [c.id for c in classes(PUPILS)] if PUPILS in permissions else [], "account": ACCOUNT in permissions, "examples": list(examples(permissions)), "next": {str(t): list(next_questions(t, permissions, "")) for t in may},
            "setup": {code: titles[title] for code, title in LESSON_OF.items() if title in titles}}
