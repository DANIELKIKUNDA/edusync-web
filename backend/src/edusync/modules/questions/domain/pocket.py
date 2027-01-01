"""« Comment… ? » without network (owner's document, 31/12/2026): what a device keeps so as to explain as the server does.

Only DATA leaves the server: the lessons of the person, the words the engine reads with, and the names of the classes and fees the person sees. The device holds no list of its own, so the two
can never drift apart; contracts/QUESTION_POCKET.json checks that both give the same lesson. No figure and no name of anybody is ever in it."""
from __future__ import annotations

from collections.abc import Set
from dataclasses import asdict
from typing import Any

from edusync.modules.questions.domain.answer import typeset
from edusync.modules.questions.domain.guides import GUIDES, OFFERED, following, held
from edusync.modules.questions.domain.question import SchoolWords
from edusync.modules.questions.domain.reading_table import table
from edusync.modules.questions.domain.refusals import as_question, lessons, no_guide, steps
from edusync.modules.questions.domain.setup_guides import SETUP


def pocket(permissions: Set[str], school: SchoolWords = SchoolWords()) -> dict[str, Any]:
    sayings = school.taught
    mine = held(permissions)
    return {
        "items": [{"title": g.title, "steps": g.steps, "why": g.why, "first": g.first, "screen": asdict(g.screen), "question": as_question(g), "actions": g.actions, "objects": g.objects,
                   "answer": asdict(typeset(steps(g))), "then": [as_question(n) for n in following(g, permissions)]} for g in mine],
        "others": [{"title": g.title, "actions": g.actions, "objects": g.objects, "answer": asdict(typeset(no_guide(g)))} for g in GUIDES if g not in mine],
        "examples": [as_question(g) for g in sorted(mine, key=SETUP.__contains__)][:4],          # the daily gestures before the settings
        "list": asdict(typeset(lessons(mine))), "unknown": asdict(typeset(no_guide(None))),
        "offered": OFFERED, "taught": [asdict(s) for s in sayings], "reading": table(), "school": {"classes": [asdict(c) for c in school.classes], "fees": [asdict(f) for f in school.fees]},
    }
