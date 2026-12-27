"""A death is apart from the dropouts (owner, 2026-12-27)."""
from __future__ import annotations

import pytest

from edusync.modules.alerts.domain import alerts
from edusync.modules.attendance.domain.roster import LEFT_LABELS
from edusync.modules.effectifs.domain.models import FGT, HeadcountRow, total_headcount
from edusync.modules.organisations.domain.pupils import DECEASED, STATES
from edusync.modules.pedagogy.domain import results as rs
from edusync.modules.pedagogy.domain.proclamation import stat_rows
from edusync.modules.schooling.domain import departures as dp


def test_a_death_leaves_the_school_as_a_departure_with_its_own_cause():
    move = dp.movement(dp.DEATH)
    assert (move.event, move.status, move.cause, move.deceased) == ("ABANDON", "ABANDON", "DEATH", True)
    assert not dp.movement("ABANDON").deceased and dp.movement("ABANDON").cause is None
    assert not dp.movement("REINTEGRATE").deceased            # a mistake is put right


def test_nothing_is_kept_of_what_somebody_writes_about_a_death():
    assert dp.reason_of(dp.DEATH, "une maladie") == "Décès"
    assert dp.reason_of("ABANDON", " Départ ") == "Départ"
    with pytest.raises(ValueError):
        dp.reason_of("ABANDON", "  ")
    with pytest.raises(ValueError):
        dp.movement("AUTRE")


def test_a_pupil_who_died_is_not_enrolled_again():
    dp.check_may_enroll(False)
    with pytest.raises(ValueError, match="Réintégrer"):
        dp.check_may_enroll(True)


def test_headcounts_add_the_deaths_apart():
    one = HeadcountRow("P", "1re A", "1A", FGT(1, 1, 2), FGT(), FGT(), FGT(1, 0, 1), FGT(0, 1, 1))
    total = total_headcount([one, one])
    assert (total.deceased.total, total.abandoned.total, total.active.total) == (2, 0, 2)


def test_a_death_is_out_of_the_ranking_and_never_among_the_dropouts():
    assert "DECEASED" in rs.GONE and "DECEASED" in rs.DEPARTED
    pupils = [{"student_id": "a", "name": "A", "sex": "F", "left": "DECEASED"}, {"student_id": "b", "name": "B", "sex": "M", "left": "ABANDON"}]
    found = rs.class_results([], next(iter(rs.STRUCTURES)), "TG", pupils, {})
    assert {r.student_id: r.status for r in found} == {"a": "DECEASED", "b": "ABANDON"}
    stats = rs.statistics(found)
    assert (stats["inscrits"]["T"], stats["abandons"]["T"], stats["deces"]["T"], stats["participants"]["T"]) == (2, 1, 1, 0)


def test_the_row_of_the_deaths_shows_only_when_there_is_one():
    assert "deces" in dict(stat_rows({"deces": {"T": 1}}))
    assert "deces" not in dict(stat_rows({"deces": {"T": 0}})) and "deces" not in dict(stat_rows({}))


def test_the_words_never_say_dropout():
    assert LEFT_LABELS["DEATH"] == STATES[DECEASED] == "Décès" and alerts._LEFT["DEATH"] == "Décès d’un élève"
