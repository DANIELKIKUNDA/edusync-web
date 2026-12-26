"""The school writes to the parents of a class, or invites them."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, time

from edusync.modules.parents.application.school import SchoolSide
from edusync.modules.parents.domain.letters import Audience, Letter
from edusync.modules.parents.domain.notices import MESSAGE, announcement
from edusync.modules.parents.domain.reach import Reach, Scopes, check_pupils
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


def _classes(register: ParentRegister, reach: Reach, wanted: tuple[str, ...]) -> list[str]:
    return reach.choose(wanted, {k["id"]: k["section_code"] for k in register.classes()})


class MailHandler(SchoolSide):
    def __init__(self, register: ParentRegister, mail: SchoolMail, scopes: Scopes, audit: AuditTrail, today: date):
        super().__init__(register, scopes)
        self.mail, self.audit, self.today = mail, audit, today

    def write(self, c: Write) -> dict:
        self._class(c.class_id)
        check_pupils(c.student_ids)
        letter = Letter(c.text, c.meet_on, c.meet_at)
        readers = self.mail.readers(c.class_id, list(c.student_ids))
        for to, words in letter.addressed(readers, self.today):
            self.mail.send(letter.kind, to, words, c.sending)
        reached = {r.student_id for r in readers}
        self.audit.record("PARENT_MESSAGE_SENT", "Class", c.class_id, {"kind": letter.kind, "pupils": len(reached)})
        return {"sent": len({r.guardian_id for r in readers}), "not_reached": [s for s in c.student_ids if s not in reached]}

    def announce(self, c: Announce) -> dict:
        words = announcement(c.text)
        classes = _classes(self.register, self.reach, c.class_ids)
        audience = Audience.of(*self.mail.households(classes))
        self.mail.send_all(MESSAGE, audience.parents, words, c.sending)
        self.audit.record("PARENT_ANNOUNCEMENT_SENT", "ParentAnnouncement", c.sending, {"classes": len(classes), "parents": len(audience.parents)})
        return audience.summary()


class MailQueries:
    """Reads only: who would receive, and what was sent."""
    def __init__(self, register: ParentRegister, outbox: SentMail, scopes: Scopes):
        self.register, self.outbox, self.reach = register, outbox, Reach(scopes)

    def audience(self, class_ids: tuple[str, ...]) -> dict:
        return Audience.of(*self.outbox.households(_classes(self.register, self.reach, class_ids))).summary()

    def sent(self) -> list[dict]:
        return self.outbox.sent(self.reach.sections())
