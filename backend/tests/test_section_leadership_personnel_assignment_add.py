"""Scoped assignment writes must check the target inside the transaction."""
from uuid import uuid4

import pytest

from edusync.modules.personnel.api.router import AssignmentCreate
from edusync.modules.personnel.application.authorize import authorize_assignment, destinations
from edusync.modules.personnel.domain.models import AssignmentScope
from edusync.modules.personnel.domain.scope import ClassPlace, InconsistentPlace, StaffOutOfScope

SECTION = AssignmentScope.SECTION
PRIMARY, SCHOOL = (("SECTION", "PRIMAIRE"),), (("SCHOOL", None),)


class Places:
    """A small school: what the port answers, and what was asked."""
    def __init__(self, section=None, classes=(), agent=True, visible=True, assignments=()):
        self._section, self._classes, self.agent, self.seen, self.assignments, self.asked = section, list(classes), agent, visible, assignments, []
    def section(self, _): self.asked.append("section"); return self._section
    def klass(self, _): self.asked.append("class"); return self._classes.pop(0) if self._classes else None
    def hold_agent(self, _): self.asked.append("hold"); return self.agent
    def visible(self, *_): self.asked.append("visible"); return self.seen
    def running_assignments(self, _):
        self.asked.append("assignments")
        return [dict(zip(("scope_type", "scope_value", "section_code", "class_code"), a)) for a in self.assignments]


def body(**changes):
    return AssignmentCreate(**{"staff_id": uuid4(), "function_id": uuid4(), "scope_type": SECTION, "scope_value": "PRIMAIRE", "section_id": uuid4(), **changes})


def test_section_can_assign_existing_visible_staff():
    places = Places("PRIMAIRE")
    authorize_assignment(places, PRIMARY, body())
    assert places.asked == ["hold", "visible", "section"]                 # the agent is locked before anything is read


@pytest.mark.parametrize("scope", [("SECTION", "SECONDAIRE"), ("CLASS", "7A")])
def test_other_section_or_class_cannot_assign(scope):
    with pytest.raises(StaffOutOfScope):
        authorize_assignment(Places("PRIMAIRE"), (scope,), body())


def test_staff_not_visible_cannot_be_assigned():
    with pytest.raises(StaffOutOfScope):
        authorize_assignment(Places("PRIMAIRE", visible=False), PRIMARY, body())


@pytest.mark.parametrize("changes", [{"scope_type": AssignmentScope.SCHOOL, "scope_value": None, "section_id": None}, {"is_primary": True}])
def test_school_or_primary_assignment_denied_for_section_grant(changes):
    places = Places("PRIMAIRE")
    with pytest.raises(StaffOutOfScope):
        authorize_assignment(places, PRIMARY, body(**changes))
    assert places.asked == []


def test_dual_section_grant_can_assign_second_section():
    authorize_assignment(Places("MATERNELLE"), (*PRIMARY, ("SECTION", "MATERNELLE")), body(scope_value="MATERNELLE"))


def test_class_grant_can_assign_exact_class():
    section = uuid4()
    b = body(scope_type=AssignmentScope.CLASS, scope_value="7A", class_id=uuid4(), section_id=None)
    authorize_assignment(Places(classes=[ClassPlace("7A", "SECONDAIRE", section)]), (("CLASS", "7A"),), b)
    with pytest.raises(StaffOutOfScope, match="incohérente"):
        authorize_assignment(Places(classes=[ClassPlace("7A", "SECONDAIRE", section)]), (("CLASS", "7A"),), b.model_copy(update={"section_id": uuid4()}))


def test_missing_staff_is_rejected_before_visibility_query():
    places = Places("PRIMAIRE", agent=False)
    with pytest.raises(StaffOutOfScope):
        authorize_assignment(places, PRIMARY, body())
    assert places.asked == ["hold"]


@pytest.mark.parametrize("changes", [{}, {"scope_type": AssignmentScope.CLASS, "scope_value": "1A", "class_id": uuid4(), "section_id": None},
                                     {"scope_type": AssignmentScope.SCHOOL, "scope_value": None}])
def test_schoolwide_grant_cannot_reference_a_foreign_place(changes):
    with pytest.raises(InconsistentPlace):
        authorize_assignment(Places(), SCHOOL, body(**changes), check_existing_staff=False)


def test_schoolwide_grant_rejects_foreign_titular_class():
    with pytest.raises(InconsistentPlace, match="titulariat"):
        authorize_assignment(Places("PRIMAIRE"), SCHOOL, body(is_titular=True, titular_class_id=uuid4()), check_existing_staff=False)


def test_a_section_cannot_name_the_titular_of_another_section():
    with pytest.raises(StaffOutOfScope, match="titulariat"):
        authorize_assignment(Places("PRIMAIRE", [ClassPlace("7A", "SECONDAIRE", uuid4())]), PRIMARY, body(is_titular=True, titular_class_id=uuid4()))


def test_schoolwide_grant_accepts_consistent_section():
    authorize_assignment(Places("PRIMAIRE"), SCHOOL, body(), check_existing_staff=False)


def test_only_the_destinations_the_write_accepts_are_offered():
    places = Places()
    places.open_sections = lambda: [{"code": "Primaire"}, {"code": "Secondaire"}]
    places.open_classes = lambda: [{"code": "1a", "section_code": "Primaire"}, {"code": "7a", "section_code": "Secondaire"}]
    out = destinations(places, (("CLASS", "7A"),))
    assert (out["sections"], [c["code"] for c in out["classes"]], out["schoolwide"]) == ([], ["7a"], False)
    assert len(destinations(places, SCHOOL)["classes"]) == 2
