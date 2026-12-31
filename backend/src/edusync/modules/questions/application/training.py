"""The team trains the engine. Every lesson leaves a trace and can be taken back."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any
from uuid import UUID

from edusync.modules.audit.domain.audit import AuditRecord
from edusync.modules.audit.ports.repositories import AuditRepository
from edusync.modules.questions.domain.phrasing import Saying
from edusync.modules.questions.domain.training import Tried, sentence_lesson, tried, word_lesson, written
from edusync.modules.questions.ports.training import Notebook, NotebookReads
from edusync.shared.application.context import ActorContext
from edusync.shared.application.errors import NotFound
from edusync.shared.domain.errors import RuleViolation


@dataclass(frozen=True, slots=True)
class Lesson:
    said: str
    means: str
    whole: bool

    def checked(self) -> Saying:
        return (sentence_lesson if self.whole else word_lesson)(self.said, self.means)


@dataclass(slots=True)
class TrainingQueries:
    reads: NotebookReads

    def page(self) -> dict[str, Any]:
        return {"waiting": [{**h, "words": written(h["words"]), "unknown": [written(w) for w in h["unknown"]]} for h in self.reads.waiting()], "taught": self.reads.taught()}

    def try_lesson(self, lesson: Lesson, sentence: str) -> Tried:
        return tried(sentence, lesson.checked(), self.reads.sayings())


@dataclass(slots=True)
class TrainHandler:
    notebook: Notebook
    audit: AuditRepository
    actor: ActorContext

    def _trace(self, action: str, entity_id: UUID, **facts: Any) -> None:
        a = self.actor
        self.audit.append(AuditRecord(action=action, entity_type="QuestionLesson", entity_id=entity_id, actor_user_id=a.user_id, school_id=None, source=a.source, new_data=facts,
                                      correlation_id=a.correlation_id, idempotency_key=a.idempotency_key))

    def teach(self, lesson: Lesson, heard_id: UUID | None) -> UUID:
        saying = lesson.checked()
        saying_id = self.notebook.teach(saying, self.actor.user_id)
        if saying_id is None:
            raise RuleViolation("Ces mots ont déjà un sens : retirez d’abord l’ancien dans « Déjà appris ».")
        if heard_id:
            self.notebook.settle(heard_id, "TAUGHT")
        self._trace("QUESTION_LESSON_TAUGHT", saying_id, said=" ".join(saying.said), means=" ".join(saying.means), whole=saying.whole)
        return saying_id

    def withdraw(self, saying_id: UUID) -> None:
        saying = self.notebook.withdraw(saying_id, self.actor.user_id)
        if saying is None:
            raise NotFound("Cette leçon n’est plus active.")
        self._trace("QUESTION_LESSON_WITHDRAWN", saying_id, said=" ".join(saying.said), means=" ".join(saying.means))

    def set_aside(self, heard_id: UUID) -> None:
        words = self.notebook.settle(heard_id, "SET_ASIDE")
        if words is None:
            raise NotFound("Cette question n’attend plus.")
        self._trace("QUESTION_SET_ASIDE", heard_id, words=words)
