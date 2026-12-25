"""What the school writes to the parents: a message, an invitation, a communiqué; and who receives it. Pure."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, time

from edusync.modules.parents.domain import notices as say
from edusync.modules.parents.domain.notices import Words


@dataclass(frozen=True, slots=True)
class Reader:
    """A parent who entered the portal, for one of his children."""
    school_id: str
    guardian_id: str
    student_id: str
    child: str


@dataclass(frozen=True, slots=True)
class Letter:
    text: str
    meet_on: date | None = None        # with a day and an hour: an invitation
    meet_at: time | None = None

    def __post_init__(self):
        if (self.meet_on is None) != (self.meet_at is None):
            raise ValueError("Choisissez le jour et l’heure.")

    @property
    def kind(self) -> str:
        return say.SUMMONS if self.meet_on else say.MESSAGE

    def addressed(self, readers: list[Reader], today: date) -> list[tuple[Reader, Words]]:
        """An invitation is about one child; a message is told once to a parent, whatever his number of children in the class."""
        if not readers:
            raise ValueError("Aucun de ces parents n’est encore entré dans le portail. Donnez-leur d’abord un code, ou appelez-les.")
        if self.meet_on and self.meet_at:
            return [(r, say.summons(r.child, self.meet_on, self.meet_at, self.text, today)) for r in readers]
        words = say.message(self.text)
        return [(r, words) for r in once_each(readers)]


@dataclass(frozen=True, slots=True)
class Audience:
    """Who a communiqué reaches, and how many pupils have nobody in the portal."""
    parents: list[Reader]
    pupils_without: int

    @classmethod
    def of(cls, readers: list[Reader], pupils_without: int) -> Audience:
        if not readers:
            raise ValueError("Aucun parent de ces classes n’est encore entré dans le portail. Donnez-leur d’abord un code.")
        return cls(once_each(readers), pupils_without)

    def summary(self) -> dict:
        return {"parents": len(self.parents), "pupils_without": self.pupils_without}


def once_each(readers: list[Reader]) -> list[Reader]:
    first: dict[str, Reader] = {}
    for r in readers:
        first.setdefault(r.guardian_id, r)
    return list(first.values())
