"""A question the engine could not answer, or answered wrong, is noted for the team, without any name."""
from __future__ import annotations

from dataclasses import dataclass

from edusync.modules.questions.domain.question import Question, SchoolWords, Unclear
from edusync.modules.questions.domain.training import KEPT_DAYS, WRONG, Heard, heard
from edusync.modules.questions.domain.understanding import understand
from edusync.modules.questions.ports.training import Names, Notes


@dataclass(slots=True)
class HearHandler:
    """Two steps: the names are read in the school, the note is written on the platform."""
    names: Names

    def unclear(self, text: str, why: Unclear) -> Heard | None:
        return heard(text, why, self.names.of_the_school())

    def wrong(self, text: str) -> Heard | None:
        """The person says the answer is not the right one."""
        q = understand(text, SchoolWords())
        found = heard(text, q if isinstance(q, Question) else Unclear(), self.names.of_the_school())
        return found and Heard(found.words, found.unknown, WRONG)


@dataclass(slots=True)
class NoteHandler:
    notes: Notes

    def note(self, heard: Heard) -> None:
        self.notes.note(heard, KEPT_DAYS)
