"""« Code du Centre » of the Examen d'État: the command cleans the code, the query gives what the frame prints."""
from uuid import uuid4

import pytest

from edusync.modules.pedagogy.application.exam_centre import ExamFrameQuery, SaveExamCentreCommand, read_centre_code, save_exam_centre
from edusync.modules.pedagogy.domain.exam_centre import centre_code


class Centres:
    def __init__(self):
        self.saved = {}

    def save(self, *, school_id, academic_year_id, class_id, code, entered_by):
        self.saved[(school_id, academic_year_id, class_id)] = code

    def centre_code(self, *, school_id, academic_year_id, class_id):
        return self.saved.get((school_id, academic_year_id, class_id), "")


def test_the_code_typed_once_is_cleaned_and_read_back_for_this_class_only():
    store, school, year, klass = Centres(), uuid4(), uuid4(), uuid4()
    assert save_exam_centre(SaveExamCentreCommand(school, year, klass, " 4021 3a ", uuid4()), store) == "40213A"
    assert read_centre_code(ExamFrameQuery(school, year, klass), store) == "40213A"
    assert read_centre_code(ExamFrameQuery(school, year, uuid4()), store) == ""


@pytest.mark.parametrize("typed", ["", "   ", "40-213", "４０", "1" * 13, "é12"])
def test_a_bad_code_is_refused_with_a_human_sentence_and_nothing_is_saved(typed):
    store = Centres()
    with pytest.raises(ValueError, match="Le code du centre"):
        save_exam_centre(SaveExamCentreCommand(uuid4(), uuid4(), uuid4(), typed, uuid4()), store)
    assert not store.saved and centre_code("1" * 12)
