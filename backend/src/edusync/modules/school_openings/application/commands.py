"""Asking for a school, accepting, refusing."""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from edusync.modules.audit.domain.audit import AuditRecord
from edusync.modules.audit.ports.repositories import AuditRepository
from edusync.modules.school_openings.domain.opening import Opening, Wish, check_room, letter, refusal, welcome
from edusync.modules.school_openings.ports.openings import EXISTING, Applicant, Founded, Managers, OpeningBook, SchoolFounder
from edusync.shared.application.context import ActorContext
from edusync.shared.application.errors import NotFound


@dataclass(slots=True)
class AskHandler:
    book: OpeningBook
    managers: Managers

    def ask(self, typed: Mapping[str, Any]) -> str:
        """The reference of the request. Asking again for the same school gives the same one, and disturbs nobody."""
        wish = Wish.typed(typed)
        known = self.book.same_waiting(wish)
        if known:
            return known.reference
        check_room(self.book.waiting_count())
        opening = Opening.asked(self.book.next_number(), wish)
        self.book.add(opening)
        self.managers.tell(*letter(opening), f"school-opening:{opening.id}")
        return opening.reference


@dataclass(slots=True)
class DecisionHandler:
    book: OpeningBook
    founder: SchoolFounder
    applicant: Applicant
    audit: AuditRepository
    actor: ActorContext

    def accept(self, opening_id: UUID) -> Founded:
        opening = self._waiting(opening_id)
        if not opening.wish.usual:
            self.actor.require("platform.school_modules.manage")
        founded = self.founder.found(opening.wish)
        opening.accept(founded.school_id)
        self._keep(opening, "SCHOOL_OPENING_ACCEPTED")
        if founded.account == EXISTING:
            self.applicant.tell(opening, *welcome(opening))
        return founded

    def refuse(self, opening_id: UUID, reason: str) -> bool:
        """True when the person is told by e-mail."""
        opening = self._waiting(opening_id)
        opening.refuse(reason)
        self._keep(opening, "SCHOOL_OPENING_REFUSED")
        return self.applicant.tell(opening, *refusal(opening))

    def _waiting(self, opening_id: UUID) -> Opening:
        opening = self.book.load(opening_id)
        if opening is None:
            raise NotFound("Demande introuvable")
        opening.check_waiting()
        return opening

    def _keep(self, opening: Opening, action: str) -> None:
        a = self.actor
        self.book.decide(opening, a.user_id)
        self.audit.append(AuditRecord(action=action, entity_type="SchoolOpening", entity_id=opening.id, actor_user_id=a.user_id, school_id=opening.school_id,
                                      source=a.source, reason=opening.refused_reason, new_data={"reference": opening.reference, "status": opening.status},
                                      correlation_id=a.correlation_id, idempotency_key=a.idempotency_key))
