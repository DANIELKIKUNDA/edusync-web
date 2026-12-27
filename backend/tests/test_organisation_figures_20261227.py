"""The dashboards of an organisation (owner, 2026-12-27): the sums, the detail, what each policy shows. No database here."""
from __future__ import annotations

from io import BytesIO
from uuid import uuid4

import pytest
from pypdf import PdfReader

from edusync.adapters.documents.organisation_figures import figures_pdf
from edusync.adapters.organisation_figures_read_model import PostgresSchoolCounts
from edusync.modules.effectifs.domain.models import FGT
from edusync.modules.organisations.application.figures import FigureQueries
from edusync.modules.organisations.domain.figures import (NO_LEVEL, NO_OPTION, NO_PUPILS, NO_YEAR, READ, UNREADABLE, ClassFigures, Heading, SchoolFigures, Synthesis)
from edusync.modules.organisations.domain.members import OBSERVER, RESPONSIBLE, OrganisationActor
from edusync.modules.organisations.domain.organisation import COORDINATION, PRIVATE
from edusync.modules.organisations.domain.policy import HEADCOUNTS, Policy
from edusync.shared.application.errors import NotFound

NURSERY, PRIMARY, SECONDARY = Heading("MATERNELLE", "Maternelle", 10), Heading("PRIMAIRE", "Primaire", 20), Heading("SECONDAIRE", "Secondaire", 30)
P1, P2 = Heading("P1", "1re primaire", 110), Heading("P2", "2e primaire", 120)
NOBODY = FGT()


def room(label, section, level, girls, boys, *, gone=NOBODY, moved=NOBODY, option=NO_OPTION):
    active = FGT(girls, boys, girls + boys)
    return ClassFigures(uuid4(), label, section, level, option, active + gone + moved, gone, moved, active)


def school(name, *classes, year="2026-2027"): return SchoolFigures.read(uuid4(), name, "Goma", year, classes)


ONE = school("École Une", room("1re A", PRIMARY, P1, 20, 10, gone=FGT(3, 1, 4)), room("1re B", PRIMARY, P1, 15, 15), room("1re M", NURSERY, NO_LEVEL, 5, 5))
TWO = school("École Deux", room("1re A", PRIMARY, P1, 10, 20, gone=FGT(1, 0, 1)), room("2e A", PRIMARY, P2, 8, 7, moved=FGT(0, 1, 1)))
EMPTY, NO_ACTIVE_YEAR = school("École Vide"), school("École Neuve", year=None)
DOWN = SchoolFigures(uuid4(), "École Muette", "", UNREADABLE)


# ---------------------------------------------------------------------------------------------------------------- the sums
def test_the_whole_adds_up_every_school():
    t = Synthesis((ONE, TWO)).total
    assert (t.schools, t.classes, t.active) == (2, 5, FGT(58, 57, 115))
    assert (t.enrolled.total, t.abandoned, t.transferred.total) == (121, FGT(4, 1, 5), 1)
    assert (t.dropout_rate, t.per_class, t.largest) == (4.1, 23, 30)


def test_sections_and_levels_keep_the_order_of_the_school_not_of_the_alphabet():
    s = Synthesis((TWO, ONE))
    assert [x.label for x in s.by_section()] == ["Maternelle", "Primaire"]
    assert [x.label for x in s.by_level()] == ["1re primaire", "2e primaire", "Niveau non précisé par l’école"]


def test_a_level_says_its_classes_and_opens_school_by_school():
    first = Synthesis((ONE, TWO)).by_level()[0]
    assert (first.classes, first.schools, first.active) == (3, 2, FGT(45, 45, 90))
    assert [(d.label, d.classes, d.active.total) for d in first.detail] == [("École Une", 2, 60), ("École Deux", 1, 30)]
    assert sum((d.active for d in first.detail), FGT()) == first.active


def test_every_way_of_grouping_gives_the_same_total():
    s = Synthesis((ONE, TWO))
    for lines in (s.by_section(), s.by_level(), s.by_school()):
        assert sum((x.active for x in lines), FGT()) == s.total.active and sum(x.classes for x in lines) == s.total.classes


def test_schools_with_the_most_dropouts_come_first_and_the_others_are_left_out():
    calm = school("École Calme", room("1re", PRIMARY, P1, 9, 9))
    assert [(x.label, x.abandoned.total) for x in Synthesis((calm, TWO, ONE)).most_dropouts()] == [("École Une", 4), ("École Deux", 1)]


def test_options_are_silent_when_no_school_has_one():
    assert Synthesis((ONE, TWO)).by_option() == []
    with_one = school("Lycée", room("3e BC", SECONDARY, NO_LEVEL, 4, 4, option=Heading("BC", "Biologie-chimie")))
    assert [x.label for x in Synthesis((ONE, with_one)).by_option()] == ["Biologie-chimie", "Sans option"]


def test_a_school_without_figures_is_named_never_counted():
    assert (ONE.state, EMPTY.state, NO_ACTIVE_YEAR.state) == (READ, NO_PUPILS, NO_YEAR)
    s = Synthesis((ONE, EMPTY, NO_ACTIVE_YEAR, DOWN))
    assert [x.name for x in s.missing] == ["École Vide", "École Neuve", "École Muette"] and s.total.schools == 1


def test_a_class_nobody_enrolled_in_is_not_counted_as_in_the_school():
    assert len(school("X", room("Vide", PRIMARY, P1, 0, 0), room("1re", PRIMARY, P1, 1, 0)).classes) == 1


def test_schools_in_different_years_are_said_so():
    assert Synthesis((ONE, school("Autre", room("1re", PRIMARY, P1, 1, 1), year="2025-2026"))).years == ["2026-2027", "2025-2026"]


def test_nothing_at_all_does_not_break():
    t = Synthesis(()).total
    assert (t.dropout_rate, t.per_class, t.largest, t.girls_share) == (0.0, 0, 0, 0.0)


# ----------------------------------------------------------------------------------------------------- what the person sees
class Schools:
    """The portfolio and the counts of the schools, in memory."""
    def __init__(self, *schools): self.held = {s.id: s for s in schools}; self.asked = []
    def _row(self, s): return {"id": s.id, "code": "ECO", "name": s.name, "city": "Goma", "province": None, "modules": ("FINANCE", "PEDAGOGY")}
    def schools(self, organisation_id, q=None): return [self._row(s) for s in self.held.values()]
    def school(self, organisation_id, school_id): return self._row(self.held[school_id]) if school_id in self.held else None
    def of(self, schools): self.asked += [s["id"] for s in schools]; return [self.held[s["id"]] for s in schools]


def reading(world, policy=None, role=RESPONSIBLE):
    return FigureQueries(world, world, OrganisationActor(uuid4(), uuid4(), "ORG-1", "Coordination Est", role, policy or Policy.model(COORDINATION)))


def test_the_home_says_everything_at_once():
    d = reading(Schools(ONE, TWO, EMPTY)).whole()
    assert d["schools"] == 3 and d["total"]["pupils"] == {"girls": 58, "boys": 57, "total": 115}
    assert [m["why"] for m in d["missing"]] == ["Aucun élève inscrit cette année"] and [x["label"] for x in d["most_dropouts"]] == ["École Une", "École Deux"]


def test_the_alert_is_the_one_of_the_organisation():
    held = {HEADCOUNTS, "MOVEMENTS"}
    low = Policy(COORDINATION, frozenset(held), dropout_alert=5)
    assert [x["label"] for x in reading(Schools(ONE, TWO), low).whole()["by_school"] if x["alarming"]] == ["École Une"]          # 4 of 74 = 5,4 %
    assert not any(x["alarming"] for x in reading(Schools(ONE, TWO)).whole()["by_school"])                                    # at 10 %


def test_when_the_movements_are_closed_no_figure_lets_guess_them():
    d = reading(Schools(ONE), Policy(COORDINATION, frozenset({HEADCOUNTS}))).whole()
    assert d["movements"] is False and d["most_dropouts"] == []
    text = str({**d, "movements": None})
    assert not any(word in text for word in ("'enrolled'", "'dropouts'", "'transfers'", "'dropout_rate'", "'alarming'"))
    assert "dropouts" not in str(reading(Schools(ONE), Policy(COORDINATION, frozenset({HEADCOUNTS}))).school(ONE.id)["classes"])


@pytest.mark.parametrize("role", [RESPONSIBLE, OBSERVER])
def test_both_roles_read_the_figures(role):
    assert reading(Schools(ONE), Policy.model(PRIVATE), role).whole()["total"]["classes"] == 3


def test_a_school_opens_to_its_classes():
    d = reading(Schools(ONE, TWO)).school(TWO.id)
    assert d["school"]["name"] == "École Deux" and [(c["label"], c["pupils"]["total"]) for c in d["classes"]] == [("1re A", 30), ("2e A", 15)] and d["missing"] is None


def test_the_school_of_another_organisation_is_never_read():
    world = Schools(ONE)
    with pytest.raises(NotFound):
        reading(world).school(uuid4())
    assert world.asked == []


# ---------------------------------------------------------------------------------------------------------- reading, paper
def test_one_school_in_trouble_does_not_stop_the_others():
    class Broken:
        def tenant_transaction(self, **_): raise RuntimeError("base arrêtée")
    rows = [{"id": uuid4(), "name": n, "city": None, "province": None} for n in ("A", "B", "C")]
    assert [(s.name, s.state) for s in PostgresSchoolCounts(Broken()).of(rows)] == [("A", UNREADABLE), ("B", UNREADABLE), ("C", UNREADABLE)]


def words(pdf): return " ".join(" ".join(p.extract_text() for p in PdfReader(BytesIO(pdf)).pages).split())


def test_the_paper_says_the_same_as_the_screen():
    text = words(figures_pdf(reading(Schools(ONE, TWO, EMPTY)).whole()))
    for expected in ("Coordination Est", "Effectifs de l’organisation", "1re primaire", "115", "Non compté — École Vide"):
        assert expected in text
    text = words(figures_pdf(reading(Schools(ONE, TWO)).school(ONE.id)))
    assert "Effectifs — École Une" in text and "1re B" in text and "École Deux" not in text


def test_the_paper_of_a_closed_policy_has_no_dropouts():
    assert "Abandons" not in words(figures_pdf(reading(Schools(ONE), Policy(COORDINATION, frozenset({HEADCOUNTS}))).whole()))
