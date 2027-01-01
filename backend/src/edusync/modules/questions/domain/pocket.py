"""« Comment… ? » without network (owner's document, 31/12/2026): what a device keeps so as to explain as the server does.

Only DATA leaves the server: the lessons of the person, and the words that recognise them. The device holds no list of its own, so the two
can never drift apart; contracts/QUESTION_POCKET.json checks that both give the same lesson. No figure and no name is ever in it."""
from __future__ import annotations

from collections.abc import Sequence, Set
from dataclasses import asdict
from typing import Any

from edusync.modules.questions.domain.answer import typeset
from edusync.modules.questions.domain.guides import GUIDES, OFFERED, following, held
from edusync.modules.questions.domain.phrasing import Saying
from edusync.modules.questions.domain.question import Topic
from edusync.modules.questions.domain.refusals import as_question, lessons, no_guide, steps
from edusync.modules.questions.domain.setup_guides import SETUP
from edusync.modules.questions.domain.understanding import ABOUT_US, PHRASES
from edusync.modules.questions.domain.vocabulary import LEARNING, SILENT


def pocket(permissions: Set[str], sayings: Sequence[Saying] = ()) -> dict[str, Any]:
    mine = held(permissions)
    return {
        "items": [{"title": g.title, "steps": g.steps, "why": g.why, "first": g.first, "screen": asdict(g.screen), "question": as_question(g), "actions": g.actions, "objects": g.objects,
                   "answer": asdict(typeset(steps(g))), "then": [as_question(n) for n in following(g, permissions)]} for g in mine],
        "others": [{"title": g.title, "actions": g.actions, "objects": g.objects, "answer": asdict(typeset(no_guide(g)))} for g in GUIDES if g not in mine],
        "examples": [as_question(g) for g in sorted(mine, key=SETUP.__contains__)][:4],          # the daily gestures before the settings
        "list": asdict(typeset(lessons(mine))), "unknown": asdict(typeset(no_guide(None))),
        "words": {"offered": OFFERED, "learning": sorted(LEARNING), "about_us": sorted(ABOUT_US), "silent": sorted(SILENT), "phrases": [{"words": sorted(w), "learn": t is Topic.LEARN} for w, t in PHRASES],
                  "taught": [asdict(s) for s in sayings]},
    }
