"""Send the weekly / monthly report to the school's responsibles by e-mail, PDF attached (owner, 2026-11-19).

Recipients are chosen by their RIGHTS, never by name: every active member who reads the recovery AND either supervises
the cash desks (promoteur, gestionnaire, chargé financier, assistant…) or produces the periodic reports (préfet,
directeur de section…). Each one receives HIS report, rebuilt with his own rights: the whole school (money part only
if he supervises the desks) or his section. Weekly reports go only to the whole-school responsibles. One message per
person and period (idempotent): sending twice the same week never sends twice.
"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from typing import Any

from edusync.modules.finance_recovery.domain.digest import paragraphs, title
from edusync.modules.finance_recovery.ports.recovery import LetterPost

READ = "finance.recovery.monthly.read"
LEADERS = ("finance.cash.other.read", "finance.reports.periodic.generate")


def letter_text(greeting: str, paragraphs: list[tuple[str, str]], signature: str) -> str:
    lines = [greeting, ""]
    for heading, body in paragraphs:
        lines += [f"{heading} : {body}" if heading else body, ""]
    lines += ["Vous trouverez le rapport complet en pièce jointe.", "", signature]
    return "\n".join(lines)


def receives(reader: Any, kind: str) -> bool:
    if READ not in reader.permissions or not any(c in reader.permissions for c in LEADERS):
        return False                                           # e.g. a cashier: reads the recovery, not a leader
    return kind != "WEEK" or any(t == "SCHOOL" for t, _ in reader.scopes_for(READ))   # the weekly letter: whole-school leaders only


@dataclass(slots=True)
class SendDigestHandler:
    post: LetterPost
    draw: Callable[..., bytes]                         # digest, greeting, classes, signature, school → the attachment

    def __call__(self, kind: str, as_of: date | None, currency: str) -> dict[str, list[str]]:
        people, school = [p for p in self.post.members() if receives(p, kind)], self.post.letterhead()
        addresses = self.post.addresses([p.user_id for p in people])
        sent, already, skipped = [], [], []
        for person in people:
            email, name = addresses.get(str(person.user_id), (None, None))
            if not email:
                skipped.append(name or str(person.user_id))
                continue
            letter = self.post.compose(person, kind, as_of, currency)
            pdf = self.draw(digest=letter.digest, greeting=letter.greeting, classes=letter.classes, signature=letter.signature, school=school)
            new = self.post.send(person, name=name, email=email, subject=title(letter.digest)[:120],
                                 body=letter_text(letter.greeting, paragraphs(letter.digest), letter.signature)[:2000],
                                 key=f"digest:{kind}:{letter.digest.start.isoformat()}:{person.user_id}"[:180],
                                 attachment=(letter.file_name, "application/pdf", pdf))
            (sent if new else already).append(name or email)
        return {"sent": sent, "already_sent": already, "without_email": skipped}
