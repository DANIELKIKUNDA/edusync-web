"""Owner 2026-12-22: a bulletin is unique for an official class across the country; with parallel classes ONE titular
changes it, for all of them. The direction keeps its section rule."""
from pathlib import Path

from edusync.modules.pedagogy.domain.model_change import may_change

ROUTE = (Path(__file__).resolve().parents[1] / "src/edusync/modules/pedagogy/api/model_changes.py").read_text(encoding="utf-8")


def test_the_titular_of_any_linked_class_may_change_it():
    assert may_change(direction_allowed=False, ref_class_code="1CG", titular_of={"1CG"})
    assert may_change(direction_allowed=False, ref_class_code="1cg", titular_of={"1CG", "2CG"})


def test_a_teacher_who_is_not_titular_of_that_level_may_not():
    assert not may_change(direction_allowed=False, ref_class_code="1CG", titular_of=set())
    assert not may_change(direction_allowed=False, ref_class_code="1CG", titular_of={"2CG"})


def test_the_direction_keeps_its_section_rule():
    assert may_change(direction_allowed=True, ref_class_code="1CG", titular_of=set())


def test_every_change_route_goes_through_the_rule():
    # no route keeps the old « direction only » gate; every draft is loaded through _may (direction or titular)
    assert "_need(actor, MANAGE)" not in ROUTE
    assert ROUTE.count("_may(conn, actor,") >= 2 and "mc.may_change(" in ROUTE
    for route in ("put_line", "remove_line", "move_line", "use_report", "apply_change", "cancel_change"):
        body = ROUTE[ROUTE.index(f"def {route}("):]
        body = body[:body.index("\n@router") if "\n@router" in body else len(body)]
        assert "_load(conn, actor, change_id" in body, route
