"""Who may place or edit an agent: pure rules, the rows they need are read by the adapter."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterable, Mapping, NamedTuple
from uuid import UUID

SCHOOL, SECTION, CLASS = "SCHOOL", "SECTION", "CLASS"


class StaffOutOfScope(PermissionError):
    """The person's section or class does not cover this agent or this destination."""


class InconsistentPlace(ValueError):
    """The destination given does not exist in this school, or its parts contradict each other."""


class ClassPlace(NamedTuple):
    code: str
    section_code: str
    section_id: UUID


@dataclass(frozen=True, slots=True)
class Grants:
    schoolwide: bool
    sections: frozenset[str]
    classes: frozenset[str]

    @classmethod
    def of(cls, scopes: Iterable[tuple[str, str | None]]) -> "Grants":
        scopes = list(scopes)
        codes = lambda wanted: frozenset(str(v).upper() for kind, v in scopes if kind == wanted and v)
        return cls(any(kind == SCHOOL for kind, _ in scopes), codes(SECTION), codes(CLASS))

    def covers_section(self, code: str | None) -> bool:
        return self.schoolwide or code in self.sections

    def covers_class(self, code: str | None, section_code: str | None) -> bool:
        return self.schoolwide or code in self.classes or section_code in self.sections


def require_placeable(grants: Grants, scope_type: str, is_primary: bool) -> None:
    if not grants.schoolwide and (scope_type == SCHOOL or is_primary):
        raise StaffOutOfScope("Affectation globale ou principale réservée au périmètre école")


def check_section(grants: Grants, code: str | None, scope_value: Any, class_id: UUID | None) -> None:
    same = code is not None and str(scope_value).upper() == code
    if grants.schoolwide:
        if not same or class_id:
            raise InconsistentPlace("Section d’affectation incohérente")
    elif not same or not grants.covers_section(code):
        raise StaffOutOfScope("Section d’affectation non autorisée")


def check_class(grants: Grants, place: ClassPlace | None, scope_value: Any, section_id: UUID | None) -> None:
    same = place is not None and str(scope_value).upper() == place.code and not (section_id and section_id != place.section_id)
    if grants.schoolwide:
        if not same:
            raise InconsistentPlace("Classe d’affectation incohérente")
    elif place is None or not grants.covers_class(place.code, place.section_code):
        raise StaffOutOfScope("Classe d’affectation non autorisée")
    elif not same:
        raise StaffOutOfScope("Référence de classe incohérente")


def check_titular(grants: Grants, place: ClassPlace | None) -> None:
    if grants.schoolwide:
        if place is None:
            raise InconsistentPlace("Classe de titulariat hors établissement")
    elif place is None or not grants.covers_class(place.code, place.section_code):
        raise StaffOutOfScope("Classe de titulariat non autorisée")


def require_every_assignment_covered(grants: Grants, assignments: list[Mapping[str, Any]]) -> None:
    """An agent shared with another section, or placed for the whole school, is not edited by one section."""
    if not assignments:
        raise StaffOutOfScope("Agent sans affectation dans le périmètre")
    for a in assignments:
        if not ((a["scope_type"] == SECTION and a["scope_value"] in grants.sections)
                or (a["scope_type"] == CLASS and grants.covers_class(a["class_code"], a["section_code"]))):
            raise StaffOutOfScope("Agent partagé ou affecté hors du périmètre autorisé")


def require_not_left(status: str) -> None:
    if status == "LEFT":
        raise ValueError("Utilisez la réactivation explicite pour un ancien agent")
