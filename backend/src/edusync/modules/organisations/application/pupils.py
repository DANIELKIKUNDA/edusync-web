"""Entering a school of the organisation: a class, a search, the file of one pupil. Reads only; what opens is decided in the domain."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Any
from uuid import UUID

from edusync.modules.organisations.domain.members import OrganisationActor
from edusync.modules.organisations.domain.pupils import STATES, Pupil, PupilSight, search_words
from edusync.modules.organisations.ports.reading import Portfolio, Row, SchoolDoors
from edusync.modules.parents.application.child import ChildQueries
from edusync.shared.application.errors import NotFound

FOUND_AT_ONCE = 40


def _pupil(p: Pupil, sight: PupilSight) -> dict[str, Any]:
    seen = {"id": str(p.id), "name": p.name, "matricule": p.matricule, "gender": p.gender, "class_id": str(p.class_id), "class_label": p.class_label}
    return seen | ({"state": p.state, "state_label": STATES[p.state]} if sight.movements else {})


@dataclass(slots=True)
class PupilQueries:
    portfolio: Portfolio
    doors: SchoolDoors
    actor: OrganisationActor
    today: date

    def of_class(self, school_id: UUID, class_id: UUID) -> dict[str, Any]:
        sight = PupilSight.lists(self.actor, self._school(school_id)["modules"])
        with self.doors.enter(school_id) as pupils:
            return self._list(pupils.of_class(class_id), sight)

    def named(self, school_id: UUID, q: str) -> dict[str, Any]:
        sight, words = PupilSight.lists(self.actor, self._school(school_id)["modules"]), search_words(q)
        with self.doors.enter(school_id) as pupils:
            return self._list(pupils.named(words, FOUND_AT_ONCE), sight)

    def one(self, school_id: UUID, student_id: UUID) -> dict[str, Any]:
        """A part that the policy or the school keeps closed is absent, not empty."""
        sight = PupilSight.file(self.actor, self._school(school_id)["modules"])
        with self.doors.enter(school_id) as pupils:
            pupil = pupils.one(student_id)
            if pupil is None or not sight.shown(pupil):
                raise NotFound("Élève introuvable dans cette école")
            seen: dict[str, Any] = {"pupil": _pupil(pupil, sight), "validated": pupil.validated}
            if sight.families:
                seen["guardians"] = [{"name": g.name, "role": g.role, "phone": g.phone, "main": g.main} for g in pupils.guardians(student_id)]
            if pupil.validated:
                child, door = ChildQueries(pupils.file(pupil), sight.opening, self.today), sight.opening
                seen |= {name: read() for name, opened, read in (("money", door.payments, child.payments), ("results", door.bulletins, child.results),
                                                                ("presence", door.attendance, child.presence)) if opened}
            return seen

    def _school(self, school_id: UUID) -> Row:
        found = self.portfolio.school(self.actor.organisation_id, school_id)
        if found is None:
            raise NotFound("École introuvable dans votre organisation")
        return found

    def _list(self, pupils: list[Pupil], sight: PupilSight) -> dict[str, Any]:
        return {"items": [_pupil(p, sight) for p in pupils if sight.shown(p)], "movements": sight.movements, "limit": FOUND_AT_ONCE}
