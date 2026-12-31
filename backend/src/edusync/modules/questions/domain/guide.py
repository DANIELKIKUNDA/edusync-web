"""One lesson: the steps to do one thing, with the very names of the buttons."""
from __future__ import annotations

from dataclasses import dataclass

from edusync.modules.questions.domain.answer import Screen


@dataclass(frozen=True, slots=True)
class Guide:
    title: str
    right: str
    steps: tuple[str, ...]
    screen: Screen
    actions: str                                 # one of these words…
    objects: str                                 # …and one of these
    why: str = ""                                # the reason of the rule, in the words of a school
    first: str = ""                              # what must be done before
