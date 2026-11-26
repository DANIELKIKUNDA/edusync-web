"""V2 lot 4f — late pupils and missing marks (owner 2026-11-26): the analysis that explains every « non classé »."""
from datetime import date

from edusync.modules.pedagogy.domain import missing as ms
from edusync.modules.pedagogy.domain import results as rs

LINES = [rs.Line("FRANCAIS", "Français", {"P1": 20, "P2": 20, "EX1": 40}), rs.Line("MATH", "Mathématiques", {"P1": 20, "P2": 20, "EX1": 40}),
         rs.Line("DESSIN", "Dessin", {"P1": 10, "P2": 10}, calculable=False)]
ENDS = {"P1": date(2026, 11, 15), "P2": date(2027, 1, 10)}


def test_a_late_pupil_is_explained_and_what_it_blocks_is_told():
    pupils = [{"student_id": "k", "name": "KASONGO Pierre"}, {"student_id": "a", "name": "AMANI Grâce"},
              {"student_id": "d", "name": "DEPART Ruth", "left": "ABANDON"}]
    marks = {"k": {"FRANCAIS": {"P2": 12}, "MATH": {"P2": 9}}, "a": {"FRANCAIS": {"P1": 15, "P2": 14}, "MATH": {"P2": 11}}}
    absent = {"a": {"MATH": {"P1"}}}
    out = ms.analyse(LINES, "SEMESTRIEL", pupils, marks, absent, ["P1", "P2"], {"k": date(2026, 11, 20), "a": date(2026, 9, 2)}, ENDS)
    assert [e["name"] for e in out] == ["AMANI Grâce", "KASONGO Pierre"]            # the abandon is never asked for marks
    amani, kasongo = out
    assert amani["courses"] == [{"course_code": "MATH", "label": "Mathématiques", "gaps": [{"period": "P1", "reason": "ABSENT"}]}]
    assert kasongo["missing"] == 2 and kasongo["arrived_on"] == "2026-11-20" and {g["reason"] for c in kasongo["courses"] for g in c["gaps"]} == {"ARRIVE_APRES"}
    assert kasongo["blocks"] == ["P1", "TOT_S1", "TG"]                                # non classé at P1, the semester and the year
    assert kasongo["sentence"] == "Arrivé le 20/11/2026 : 2 cotes à donner (1re période). Sans elles, non classé : 1re période, 1er semestre, année."
    assert all(c["course_code"] != "DESSIN" for e in out for c in e["courses"])     # a non calculable course never blocks


def test_everyone_complete_gives_nothing_to_do():
    marks = {"a": {"FRANCAIS": {"P1": 1}, "MATH": {"P1": 2}}}
    assert ms.analyse(LINES, "SEMESTRIEL", [{"student_id": "a", "name": "A"}], marks, {}, ["P1"], {}, ENDS) == []


def test_a_pupil_imported_during_the_year_with_marks_is_never_taken_for_late():
    """The enrollment date of an imported school is the day of the import: one mark of the period proves he was there."""
    marks = {"i": {"FRANCAIS": {"P1": 12}}}
    out = ms.analyse(LINES, "SEMESTRIEL", [{"student_id": "i", "name": "IMPORTE Jean"}], marks, {}, ["P1"], {"i": date(2026, 11, 25)}, ENDS)
    assert out[0]["courses"][0]["gaps"] == [{"period": "P1", "reason": "NON_DONNEE"}] and out[0]["arrived_on"] is None


def test_a_catch_up_mark_does_not_turn_a_late_pupil_into_a_present_one():
    marks = {"k": {"FRANCAIS": {"P1": 12}}}                                           # the titular gave the first one
    out = ms.analyse(LINES, "SEMESTRIEL", [{"student_id": "k", "name": "K"}], marks, {}, ["P1"], {"k": date(2026, 11, 20)}, ENDS,
                     {("k", "FRANCAIS", "P1")})
    assert out[0]["courses"] == [{"course_code": "MATH", "label": "Mathématiques", "gaps": [{"period": "P1", "reason": "ARRIVE_APRES"}]}]
