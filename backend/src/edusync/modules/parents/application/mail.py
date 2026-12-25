"""The school writes to the parents of a class, or invites them."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, time

from edusync.modules.parents.application.school import MOST, SchoolSide, Scopes, covers, sections_of
from edusync.modules.parents.domain import notices as say
from edusync.modules.parents.ports.notices import SchoolMail, SentMail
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


@dataclass(frozen=True, slots=True)
class Announce:
    """One « communiqué » for many classes."""
    class_ids: tuple[str, ...]
    text: str
    sending: str


NOBODY = "Aucun parent de ces classes n’est encore entré dans le portail. Donnez-leur d’abord un code."


def classes_covered(register: ParentRegister, scopes: Scopes, class_ids: tuple[str, ...]) -> list[str]:
    classes = sorted(set(class_ids))
    if not classes:
        raise ValueError("Choisissez au moins une classe.")
    if not set(classes) <= {k["id"] for k in register.classes() if covers(scopes, k["section_code"])}:
        raise PermissionError("Une de ces classes n’est pas dans votre section.")
    return classes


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

    def announce(self, c: Announce) -> dict:
        words = say.announcement(c.text)
        classes = classes_covered(self.register, self.scopes, c.class_ids)
        parents, without = self.mail.households(classes)
        if not parents:
            raise ValueError(NOBODY)
        self.mail.send_all(say.MESSAGE, parents, words, c.sending)
        self.audit.record("PARENT_ANNOUNCEMENT_SENT", "ParentAnnouncement", c.sending, {"classes": len(classes), "parents": len(parents)})
        return {"parents": len(parents), "pupils_without": without}


class MailQueries:
    """Reads only: who would receive, and what was sent."""
    def __init__(self, register: ParentRegister, outbox: SentMail, scopes: Scopes):
        self.register, self.outbox, self.scopes = register, outbox, scopes

    def audience(self, class_ids: tuple[str, ...]) -> dict:
        parents, without = self.outbox.households(classes_covered(self.register, self.scopes, class_ids))
        if not parents:
            raise ValueError(NOBODY)
        return {"parents": len(parents), "pupils_without": without}

    def sent(self) -> list[dict]:
        return self.outbox.sent(sections_of(self.scopes))
