"""« Noter la réponse de la famille ». Nothing else: no payment, no reduction, no message."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from typing import Any
from uuid import UUID

from edusync.modules.finance_agent.domain.families import Answer
from edusync.modules.finance_agent.ports.desk import AgentFacts, FamilyAnswers, Trail


@dataclass(frozen=True, slots=True)
class RecordAnswer:
    family_id: UUID
    outcome: str
    promised_on: date | None
    note: str | None
    answered_at: datetime                  # when the person really noted it, also when the phone had no network


@dataclass(slots=True)
class RecordAnswerHandler:
    facts: AgentFacts
    answers: FamilyAnswers
    trail: Trail

    def __call__(self, command: RecordAnswer) -> dict[str, Any]:
        answer = Answer.of(command.outcome, command.answered_at.date(), command.promised_on, command.note)
        year = self.facts.year()
        if year is None or not self.answers.follows(command.family_id, year["id"]):
            raise LookupError("Cette famille n’est pas dans votre périmètre")
        kept = self.answers.keep(command.family_id, year["id"], answer, command.answered_at)
        self.trail.record("FINANCE_FAMILY_ANSWER_RECORDED", "Family", command.family_id,
                          {"answer_id": kept, "outcome": answer.outcome, "promised_on": answer.promised_on, "note": answer.note})
        return {"id": str(kept), "family_id": str(command.family_id), "outcome": answer.outcome,
                "promised_on": answer.promised_on.isoformat() if answer.promised_on else None}
