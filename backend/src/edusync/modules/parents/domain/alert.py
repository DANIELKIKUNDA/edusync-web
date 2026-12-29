"""How the phone of a parent rings. Pure. A parent does not open the application every day: what concerns his child makes the
phone sound and vibrate at once, and one touch opens the right page (owner, 2026-12-29). Never a name nor an amount: a lock
screen may be read by anybody."""
from __future__ import annotations

from dataclasses import dataclass

from edusync.modules.parents.domain import notices as say

HOME = "/parents"
_PAGE = {say.PAYMENT: "payments", say.CANCELLED: "payments", say.ABSENCE: "presence", say.LATE: "presence", say.RESULTS: "results"}
_TOUCH = {say.PAYMENT: "Touchez pour voir le reçu.", say.RESULTS: "Touchez pour voir les résultats."}


@dataclass(frozen=True, slots=True)
class Alert:
    title: str
    text: str
    link: str


def alert(kind: str, title: str, school: str, student_id: str, source_key: str) -> Alert:
    """`source_key` is the payment when the notice is about one: its receipt opens at the first touch."""
    told = say.ANNOUNCEMENT if title == say.ANNOUNCEMENT else say.ON_LOCK_SCREEN[kind]
    page = _PAGE.get(kind)
    link = f"{HOME}?enfant={student_id}&voir={page}" if page else HOME
    return Alert(f"{told} — {school}", _TOUCH.get(kind, "Touchez pour lire."), f"{link}&recu={source_key}" if kind == say.PAYMENT else link)
