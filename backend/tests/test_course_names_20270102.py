"""Found by the inspection of 02/01/2027: a teacher read « Expression Orale » twice, and a class without course broke the bulletins."""
import pytest

from edusync.adapters.documents import bulletin_pdf as bp
from edusync.modules.pedagogy.domain.course_names import told_apart
from edusync.modules.pedagogy.domain.followup import unfinished


def _cell(code, label, sub, graded=0, room="c1"):
    return {"membership_id": "m", "user_id": "u", "class_id": room, "class_label": "1re A", "course_code": code, "course_label": label, "subdomain": sub, "pupils": 4, "graded": graded, "has_exam": True, "max_p1": 10}


def test_two_courses_of_the_same_name_are_told_apart():
    names = told_apart([("a", "F", "Expression Orale", "FRANÇAIS"), ("a", "L", "Expression Orale", "LANGUES CONGOLAISES"), ("a", "M", "Musique", "ARTS"), ("b", "F", "Expression Orale", "FRANÇAIS")])
    assert names["a", "F"] == "Expression Orale (Français)" and names["a", "L"] == "Expression Orale (Langues congolaises)"
    assert names["a", "M"] == "Musique" and names["b", "F"] == "Expression Orale"


def test_the_marks_still_to_give_say_which_course():
    """Even when the other course of that name is finished."""
    items = unfinished([_cell("F", "Expression Orale", "FRANÇAIS"), _cell("L", "Expression Orale", "LANGUES CONGOLAISES", graded=4)], "P1")[0]["items"]
    assert [i["course_label"] for i in items] == ["Expression Orale (Français)"]


def test_a_programme_without_course_is_said():
    with pytest.raises(bp.BulletinError, match="aucun cours"):
        bp.bulletins_pdf("1CG", [], bp.SchoolHeader(name="E"), [bp.PupilBulletin(name="X")])
