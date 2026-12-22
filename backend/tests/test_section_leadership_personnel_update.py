"""Scoped personnel mutations: shared staff must be denied (unit security gates)."""
from uuid import uuid4

import pytest

from edusync.modules.personnel.application.authorize import authorize_update
from edusync.modules.personnel.domain.scope import StaffOutOfScope, require_not_left

PRIMARY = (("SECTION", "PRIMAIRE"),)
IN_PRIMARY, IN_7A = ("SECTION", "PRIMAIRE", "PRIMAIRE", None), ("CLASS", "7A", "SECONDAIRE", "7A")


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


def test_section_only_staff_can_be_edited():
    places = Places(assignments=[IN_PRIMARY])
    authorize_update(places, PRIMARY, uuid4())
    assert places.asked == ["hold", "assignments"]


def test_class_in_section_can_be_edited():
    authorize_update(Places(assignments=[IN_7A]), (("SECTION", "SECONDAIRE"),), uuid4())
    authorize_update(Places(assignments=[IN_7A]), (("CLASS", "7A"),), uuid4())


def test_multiple_grants_allow_multi_section_staff():
    authorize_update(Places(assignments=[IN_PRIMARY, ("SECTION", "MATERNELLE", "MATERNELLE", None)]), (*PRIMARY, ("SECTION", "MATERNELLE")), uuid4())


@pytest.mark.parametrize("assignments", [[IN_PRIMARY, ("SECTION", "SECONDAIRE", "SECONDAIRE", None)], [IN_PRIMARY, ("SCHOOL", None, None, None)], []])
def test_shared_global_or_unassigned_staff_cannot_be_edited(assignments):
    with pytest.raises(StaffOutOfScope):
        authorize_update(Places(assignments=assignments), PRIMARY, uuid4())


def test_class_grant_does_not_edit_entire_section():
    with pytest.raises(StaffOutOfScope):
        authorize_update(Places(assignments=[IN_PRIMARY]), (("CLASS", "1A"),), uuid4())


def test_explicit_schoolwide_scope_needs_no_assignment_check():
    places = Places()
    authorize_update(places, (("SCHOOL", None),), uuid4())
    assert places.asked == []


def test_missing_staff_is_not_found_before_assignment_inspection():
    places = Places(agent=False)
    with pytest.raises(LookupError):
        authorize_update(places, PRIMARY, uuid4())
    assert places.asked == ["hold"]


def test_missing_scope_rejected_without_any_assignment_read():
    places = Places(assignments=[IN_PRIMARY])
    with pytest.raises(StaffOutOfScope):
        authorize_update(places, (), uuid4())
    assert places.asked == ["hold"]


def test_a_former_agent_is_reactivated_explicitly():
    with pytest.raises(ValueError, match="réactivation"):
        require_not_left("LEFT")
