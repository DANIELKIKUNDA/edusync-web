"""V2 lot 4d — the primary bulletins (degré élémentaire 1re-2e, moyen 3e-4e, terminal 5e, 6e): the real MINEDUC pages,
three trimesters, sous-totals, the pupil's totals on the « Maxima généraux » row (owner 2026-11-26: « continue »)."""
import io

from pypdf import PdfReader

from edusync.modules.pedagogy.application import bulletin_pdf as bp
from edusync.modules.pedagogy.domain import results as rs
from edusync.modules.pedagogy.domain.referential import load

REF = load()
PROG = {p["class"]: sorted(p["lines"], key=lambda l: l["order"]) for p in REF.programmes}
LABEL = {c["code"]: c["label"] for c in REF.courses}


def _lines(cls):
    return [rs.Line(l["course"], LABEL[l["course"]], dict(zip(rs.SIMPLE, l["max"])), calculable=l["calculable"], has_exam=l["exam"]) for l in PROG[cls]]


def test_every_primary_class_has_its_official_page_mapped_course_by_course():
    for cls in ("1PR", "2PR", "3PR", "4PR", "5PR", "6PR"):
        lay = bp.layout_for(cls)
        assert lay and lay["family"] == "PRI_TRIM", cls
        assert list(lay["columns"]) == list(bp.TRIMESTER_COLUMNS) and len(lay["max_columns"]) == 8
        assert lay["courses"][cls] == [l["course"] for l in PROG[cls]] and len(lay["rows"]) == len(PROG[cls])
        assert set(lay["summary"]) == {"GENERAL", "POURCENTAGE", "PLACE", "NBRE", "APPLICATION", "CONDUITE"}
        assert lay["subtotals"] and all(set(s["courses"]) <= set(lay["courses"][cls]) for s in lay["subtotals"])
        xs = list(lay["columns"].values()); assert xs == sorted(xs)
        assert {"province", "ville", "commune", "ecole", "eleve", "sexe", "ne_a", "classe"} <= set(lay["fields"]), cls


def test_a_sous_total_only_when_every_mark_of_its_courses_is_there():
    lines = _lines("1PR")
    lay = bp.layout_for("1PR")
    first = lay["subtotals"][0]["courses"]                                # Langues congolaises: expression orale + écrite
    marks = {c: {"P1": 10} for c in first}
    def written(m):                                                       # only what EduSync writes (the State prints maxima)
        return PdfReader(io.BytesIO(bp._overlay(lay, "1PR", lines, bp.SchoolHeader(), bp.PupilBulletin(name="A", marks=m, printable_columns=("P1",)),
                                                "2026-2027"))).pages[0].extract_text().split()
    assert written(marks).count("20") == 1 and written(marks).count("10") == 2    # 10 + 10 → the sous-total 20
    assert "20" not in written({first[0]: {"P1": 10}})                        # one blank: no sous-total
    complete = bp.bulletins_pdf("1PR", lines, bp.SchoolHeader(), [bp.PupilBulletin(name="A", marks=marks, printable_columns=("P1",))], "2026-2027")
    assert "DEGRE ELEMENTAIRE" in PdfReader(io.BytesIO(complete)).pages[0].extract_text().replace("’", "'")


def test_a_trimester_pupil_gets_totals_percentage_place_and_conduct():
    lines = _lines("5PR")
    marks = {l.course_code: {k: v // 2 + 1 for k, v in l.maxima.items() if v} for l in lines}
    res = {col: rs.class_results(lines, "TRIMESTRIEL", col, [{"student_id": "x", "name": "X"}], {"x": marks})[0] for col in bp.TRIMESTER_COLUMNS}
    pdf = bp.bulletins_pdf("5PR", lines, bp.SchoolHeader(), [bp.PupilBulletin(name="X", marks=marks, column_results=res, participants=31,
                           conduct={"P1": "TB"}, printable_columns=bp.TRIMESTER_COLUMNS)], "2026-2027")
    text = PdfReader(io.BytesIO(pdf)).pages[0].extract_text()
    assert str(res["TG"].total) in text.split() and rs.show_percent(res["TG"].percent) in text and "31" in text.split() and "TB" in text
