"""What is written on the official bulletin can be read (look at the 130 models, 2027-01-02)."""
import io

import pytest
from pypdf import PdfReader

from edusync.adapters.documents import bulletin_pdf as bp
from edusync.modules.pedagogy.domain import results as rs
from edusync.modules.pedagogy.domain.referential import load


def _lines(ref_class):
    programme = next(p for p in load().programmes if p["class"] == ref_class)
    return [rs.Line(x["course"], x["course"], dict(zip(rs.SIMPLE, x["max"])), calculable=x["calculable"], has_exam=x["exam"])
            for x in sorted(programme["lines"], key=lambda x: x["order"])]


class Pen:
    def __init__(self):
        self.white = []

    def rect(self, x, y, w, h, **_):
        self.white.append((x, y, x + w, y + h))

    def __getattr__(self, _):
        return lambda *a, **k: None


@pytest.mark.parametrize("ref_class", sorted({c for p in bp.layouts()["pages"].values() if p.get("hatches") for c in p["classes"]}))
def test_the_bars_never_cover_the_exam_cell_of_a_course_with_an_exam(ref_class):
    layout, lines, pen = bp.layout_for(ref_class), _lines(ref_class), Pen()
    H = layout["size"][1]
    bp._clear_hatches(pen, H, layout, ref_class, lines)
    by_code = {line.course_code: line for line in lines}
    for hatch in layout["hatches"]:
        x0, y0, x1, y1 = hatch["box"]
        for row, code in zip(layout["rows"], layout["courses"][ref_class]):
            exam = code in by_code and rs.course_cell(by_code[code], "SEMESTRIEL", hatch["cell"], {})[1]
            touched = min(y1, row["y"]) - max(y0, row["y"] - 6) > .5
            cleaned = any(a <= x0 and c >= x1 and H - d <= row["y"] - 6 and H - b >= row["y"] for a, b, c, d in pen.white)
            if exam and touched:
                assert cleaned, (ref_class, code, hatch["cell"])
            if not exam:
                assert not cleaned, (ref_class, code, "les barres restent sur un cours sans examen")


def _written(ref_class, commune="Kampemba"):
    pupil = bp.PupilBulletin(name="KALENGA Naomi", sex="F", birth_place="Lubumbashi", birth_date="14/03/2011", class_label=ref_class, marks={}, column_results={},
                             participants=1, conduct={}, printable_columns=())
    layout = bp.layout_for(ref_class)
    page = PdfReader(io.BytesIO(bp._overlay(layout, ref_class, _lines(ref_class), bp.SchoolHeader(name="Institut", city="Likasi", commune=commune), pupil))).pages[0]
    found = []
    page.extract_text(visitor_text=lambda text, cm, tm, *_: found.append((text.strip(), tm[4])) if text.strip() else None)
    return found


@pytest.mark.parametrize("ref_class,label_end", [("7EB", 115.6), ("8EB", 113.8)])
def test_the_commune_is_written_after_its_label(ref_class, label_end):
    assert next(x for text, x in _written(ref_class) if "Kampemba" in text) > label_end
