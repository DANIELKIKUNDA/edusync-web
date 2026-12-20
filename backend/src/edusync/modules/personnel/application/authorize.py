"""Authorization of the exact destination or agent, inside the same transaction as the write."""
from __future__ import annotations

from typing import Any
from uuid import UUID

from edusync.modules.personnel.domain import scope as rules
from edusync.modules.personnel.ports.places import StaffPlaces

Scopes = tuple[tuple[str, str | None], ...]


def authorize_assignment(places: StaffPlaces, scopes: Scopes, body: Any, *, check_existing_staff: bool = True) -> None:
    """A section grant can assign an already-visible agent only inside its section. A CLASS grant can assign only that class.
    SCHOOL assignments and primary changes remain schoolwide operations. A SCHOOL grant authorizes the scope, not
    foreign-school references."""
    grants, kind = rules.Grants.of(scopes), str(getattr(body.scope_type, "value", body.scope_type))
    rules.require_placeable(grants, kind, body.is_primary)
    if not grants.schoolwide and check_existing_staff and not (places.hold_agent(body.staff_id) and places.visible(body.staff_id, scopes)):
        raise rules.StaffOutOfScope("Agent hors du périmètre autorisé")
    if kind == rules.SECTION:
        rules.check_section(grants, places.section(body.section_id), body.scope_value, body.class_id)
    elif kind == rules.CLASS:
        rules.check_class(grants, places.klass(body.class_id), body.scope_value, body.section_id)
    elif kind != rules.SCHOOL or body.section_id or body.class_id or body.scope_value:
        raise rules.InconsistentPlace("Périmètre école incohérent")
    if body.titular_class_id:
        rules.check_titular(grants, places.klass(body.titular_class_id))


def authorize_update(places: StaffPlaces, scopes: Scopes, staff_id: UUID) -> None:
    """A scoped edit is allowed only if EVERY active assignment is in scope."""
    grants = rules.Grants.of(scopes)
    if grants.schoolwide:
        return
    if not places.hold_agent(staff_id):
        raise LookupError("Agent introuvable dans cet établissement")
    if not grants.sections and not grants.classes:
        raise rules.StaffOutOfScope("Périmètre de modification absent")
    rules.require_every_assignment_covered(grants, places.running_assignments(staff_id))


def destinations(places: StaffPlaces, scopes: Scopes) -> dict[str, Any]:
    """Only the sections and classes the write would accept."""
    grants = rules.Grants.of(scopes)
    return {"sections": [s for s in places.open_sections() if grants.covers_section(str(s["code"]).upper())],
            "classes": [c for c in places.open_classes() if grants.covers_class(str(c["code"]).upper(), str(c["section_code"]).upper())],
            "schoolwide": grants.schoolwide}
