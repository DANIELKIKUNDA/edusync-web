"""The school writes to the parents of a class, or invites them."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, time

from edusync.modules.parents.application.school import MOST, SchoolSide, Scopes, sections_of
from edusync.modules.parents.domain import notices as say
from edusync.modules.parents.ports.notices import SchoolMail
from edusync.modules.parents.ports.school import AuditTrail, ParentRegister

SEND = "parents.message.send"


@dataclass(frozen=True, slots=True)
class Write:
    class_id: str
    student_ids: tuple[str, ...]
    text: str
    sending: str                       # the same sending received twice is written once
    meet_on: date | None = None        # with a day and an hour: an invitation
    meet_at: time | None = None


class MailHandler(SchoolSide):
    def __init__(self, register: ParentRegister, mail: SchoolMail, scopes: Scopes, audit: AuditTrail, today: date):
        super().__init__(register, scopes)
        self.mail, self.audit, self.today = mail, audit, today

    def write(self, c: Write) -> dict:
        self._class(c.class_id)
        if not c.student_ids or len(c.student_ids) > MOST:
            raise ValueError(f"Choisissez entre 1 et {MOST} élèves.")
        if (c.meet_on is None) != (c.meet_at is None):
            raise ValueError("Choisissez le jour et l’heure.")
        kind = say.SUMMONS if c.meet_on else say.MESSAGE
        readers = self.mail.readers(c.class_id, list(c.student_ids))
        if not readers:
            raise ValueError("Aucun de ces parents n’est encore entré dans le portail. Donnez-leur d’abord un code, ou appelez-les.")
        told: set[str] = set()
        for to in readers:
            if kind == say.MESSAGE and to.guardian_id in told:        # brothers and sisters in the class: the same message once
                continue
            told.add(to.guardian_id)
            words = say.summons(to.child, c.meet_on, c.meet_at, c.text, self.today) if c.meet_on and c.meet_at else say.message(c.text)
            self.mail.send(kind, to, words, c.sending)
        reached = {r.student_id for r in readers}
        self.audit.record("PARENT_MESSAGE_SENT", "Class", c.class_id, {"kind": kind, "pupils": len(reached)})
        return {"sent": len(told), "not_reached": [s for s in c.student_ids if s not in reached]}

    def sent(self) -> list[dict]:
        return self.mail.sent(sections_of(self.scopes))
