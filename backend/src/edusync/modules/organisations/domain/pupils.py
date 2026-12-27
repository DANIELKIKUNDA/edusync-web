"""Entering a school of the organisation, read only: who is shown, and which parts of a pupil's file open.

Two settings of the policy: `PUPIL_NAMES` opens the lists, `ENTER_SCHOOL` opens the file of one pupil. Inside the file each part
follows its own setting. When the movements are closed, a pupil who left is not shown at all: showing him would tell it."""
from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from uuid import UUID

from edusync.modules.organisations.domain.members import OrganisationActor
from edusync.modules.organisations.domain.policy import ATTENDANCE, ENTER_SCHOOL, FAMILIES, MONEY, MOVEMENTS, PUPIL_NAMES, RESULTS
from edusync.modules.parents.domain.opening import Opening
from edusync.shared.domain.errors import RuleViolation

PRESENT, LEFT, MOVED, DECEASED = "PRESENT", "LEFT", "MOVED", "DECEASED"
STATES = {PRESENT: "À l’école", LEFT: "Abandon", MOVED: "Transféré", DECEASED: "Décès"}
SHORTEST_SEARCH = 2


@dataclass(frozen=True, slots=True)
class Pupil:
    id: UUID
    name: str
    matricule: str | None
    gender: str | None
    class_id: UUID
    class_label: str
    abandoned: bool = False
    transferred: bool = False
    deceased: bool = False
    validated: bool = True                        # a draft enrolment has no money, no marks and no calls yet

    @property
    def state(self) -> str:
        return DECEASED if self.deceased else LEFT if self.abandoned else MOVED if self.transferred else PRESENT


@dataclass(frozen=True, slots=True)
class Guardian:
    name: str
    role: str
    phone: str | None
    main: bool


@dataclass(frozen=True, slots=True)
class PupilSight:
    movements: bool
    families: bool
    opening: Opening                              # the same four doors as for a parent, opened here by the organisation's policy

    @classmethod
    def lists(cls, actor: OrganisationActor, modules: Iterable[str]) -> "PupilSight":
        held = frozenset(modules)
        actor.require_at(PUPIL_NAMES, held)
        sees = actor.sees_at(held)
        return cls(MOVEMENTS in sees, FAMILIES in sees, Opening(payments=MONEY in sees, bulletins=RESULTS in sees, attendance=ATTENDANCE in sees, conduct=False))

    @classmethod
    def file(cls, actor: OrganisationActor, modules: Iterable[str]) -> "PupilSight":
        held = frozenset(modules)
        actor.require_at(ENTER_SCHOOL, held)
        return cls.lists(actor, held)

    def shown(self, pupil: Pupil) -> bool:
        return self.movements or pupil.state == PRESENT


def search_words(q: str) -> str:
    words = " ".join(q.split())
    if len(words) < SHORTEST_SEARCH:
        raise RuleViolation("Écrivez au moins deux lettres du nom.", 422)
    return words
