"""V2 lot 4d — the bulletins by domains (CTEB 7e-8e, humanités scientifiques 1re-3e): the real MINEDUC pages, sous-totals per
sub-domain, the general maxima in red in the MAX columns (owner 2026-11-26: « MAXIMA GÉNÉRAUX toujours en rouge »)."""
import io

from pypdf import PdfReader

from edusync.modules.pedagogy.application import bulletin_pdf as bp
from edusync.modules.pedagogy.domain import results as rs
from edusync.modules.pedagogy.domain.referential import load

REF = load()
PROG = {p["class"]: sorted(p["lines"], key=lambda l: l["order"]) for p in REF.programmes}
LABEL = {c["code"]: c["label"] for c in REF.courses}
DOMAIN_CLASSES = ("7EB", "8EB", "1SC", "2SC", "3SC")


def _lines(cls):
    return [rs.Line(l["course"], LABEL[l["course"]], dict(zip(rs.SIMPLE, l["max"])), calculable=l["calculable"], has_exam=l["exam"]) for l in PROG[cls]]


def _written(cls, pupil):
    """Only what EduSync writes (the State prints the maxima of each course)."""
    return PdfReader(io.BytesIO(bp._overlay(bp.layout_for(cls), cls, _lines(cls), bp.SchoolHeader(), pupil, "2026-2027"))).pages[0]


def test_every_domain_class_has_its_official_page_mapped_course_by_course():
    for cls in DOMAIN_CLASSES:
        lay = bp.layout_for(cls)
        assert lay and lay["family"] == "SEM_DOMAINS", cls
        assert list(lay["columns"]) == list(bp.SEMESTER_COLUMNS) and set(lay["max_columns"]) == set(bp.DOMAIN_MAX)
        assert lay["courses"][cls] == [l["course"] for l in PROG[cls]] and len(lay["rows"]) == len(PROG[cls]), cls
        assert set(lay["summary"]) == {"MAXIMA_GENERAUX", "TOTAUX", "POURCENTAGE", "PLACE", "APPLICATION", "CONDUITE"}, cls
        assert lay["subtotals"] and all(set(s["courses"]) <= set(lay["courses"][cls]) for s in lay["subtotals"]), cls
        xs = sorted(list(lay["columns"].values()) + list(lay["max_columns"].values()))
        assert len(set(xs)) == 16 and xs[-1] < lay["size"][0], cls                       # 16 distinct cells, inside the page
        assert len(lay["fields"]["ne_le"]["slashes"]) == 2, cls


def test_general_maxima_in_red_in_the_max_columns_and_a_sous_total_only_when_complete():
    lines = _lines("7EB")
    lay = bp.layout_for("7EB")
    first = lay["subtotals"][0]["courses"]                                               # Sous-domaine des mathématiques
    marks = {c: {"P1": 3} for c in first}
    page = _written("7EB", bp.PupilBulletin(name="A", marks=marks, printable_columns=("P1",)))
    words = page.extract_text().split()
    general = rs.pupil_column(lines, "SEMESTRIEL", "TG", {})[1]
    assert str(general) in words and str(3 * len(first)) in words                         # 3 200 written, sous-total 12
    stream = page.get_contents().get_data().decode("latin-1")
    assert ".752941 0 0 rg" in stream                                                     # red (maxima; marks under half)
    gap = dict(marks); gap.pop(first[0])
    assert str(3 * (len(first) - 1)) not in _written("7EB", bp.PupilBulletin(name="A", marks=gap, printable_columns=("P1",))).extract_text().split()


def test_a_complete_pupil_of_3sc_gets_totals_place_and_the_birth_date_in_its_gaps():
    lines = _lines("3SC")
    marks = {l.course_code: {k: v // 2 + 1 for k, v in l.maxima.items() if v} for l in lines}
    res = {col: rs.class_results(lines, "SEMESTRIEL", col, [{"student_id": "x", "name": "X"}], {"x": marks})[0] for col in bp.SEMESTER_COLUMNS}
    pdf = bp.bulletins_pdf("3SC", lines, bp.SchoolHeader(), [bp.PupilBulletin(name="X", birth_date="21/01/2013", marks=marks, column_results=res,
                           participants=44, conduct={"P1": "TB"}, printable_columns=bp.SEMESTER_COLUMNS)], "2026-2027")
    text = PdfReader(io.BytesIO(pdf)).pages[0].extract_text()
    assert "HUMANITES SCIENTIFIQUES" in text.replace("É", "E")
    assert str(res["TG"].total) in text.split() and rs.show_percent(res["TG"].percent) in text and "TB" in text
    assert {"21", "01", "2013"} <= set(text.split()) and "21/01/2013" not in text            # never over the State's slashes


def test_the_misprinted_3sc_maxima_are_covered_and_rewritten_exam_double_of_the_period():
    """Owner 2026-11-26: « l'examen est toujours le double de la période » — the 3SC page prints 20 / 40 / 80 for two courses."""
    lay, lines = bp.layout_for("3SC"), _lines("3SC")
    wrong = [(p["cell"], p["n"], right) for p, right in bp.expected_maxima(lay, "3SC", lines) if p["n"] != right]
    assert sorted(wrong) == sorted([(c, n, r) for c, n, r in (("MAX_EX1", 20, 40), ("MAX_S1", 40, 80), ("MAX_EX2", 20, 40), ("MAX_S2", 40, 80),
                                                                ("MAX_TG", 80, 160))] * 2
                                   + [("MAX_EX1", 80, 120), ("MAX_S1", 160, 240), ("MAX_EX2", 80, 120), ("MAX_S2", 160, 240), ("MAX_TG", 320, 480)])
    words = _written("3SC", bp.PupilBulletin(name="A")).extract_text().split()
    assert words.count("480") == 1 and words.count("240") == 2 and words.count("160") == 2   # sous-total S1, S2, TG; TG of both courses
    for cls in ("7EB", "8EB", "1SC", "2SC"):                                                 # the other pages are right: nothing covered
        assert all(p["n"] == r for p, r in bp.expected_maxima(bp.layout_for(cls), cls, _lines(cls))), cls


def test_the_number_after_the_place_counts_the_classified_pupils_only():
    """Owner 2026-11-26: « pour le nombre d'élèves pour la place on compte seulement les élèves classés »."""
    for cls in ("7EB", "1CG", "2PR"):
        lines = _lines(cls)
        marks = {l.course_code: {"P1": l.maxima["P1"]} for l in lines if l.maxima.get("P1")}
        r = rs.class_results(lines, "TRIMESTRIEL" if cls.endswith("PR") else "SEMESTRIEL", "P1", [{"student_id": "x", "name": "X"}], {"x": marks})[0]
        pupil = bp.PupilBulletin(name="X", marks=marks, column_results={"P1": r}, participants=44, classified={"P1": 37}, printable_columns=("P1",))
        words = PdfReader(io.BytesIO(bp._overlay(bp.layout_for(cls), cls, lines, bp.SchoolHeader(), pupil, "2026-2027"))).pages[0].extract_text().split()
        assert "37" in words and "44" not in words, cls


def test_the_humanities_misprints_are_covered_too_and_only_them():
    """Lot 4h: every printed « MAXIMA » row of the 106 humanities pages read; exactly two misprints of the State — 2HYDRO
    Français exam 10 for 100, Coupe-couture (1re-2e) Couture artisanale TG 40 for 400."""
    wrong = {}
    for p in REF.programmes:
        lay = bp.layout_for(p["class"])
        if lay and lay["family"] == "SEM_MAXIMA":
            w = [(x["cell"], x["n"], r) for x, r in bp.expected_maxima(lay, p["class"], _lines(p["class"])) if x["n"] != r and r > 0]
            if w:
                wrong[p["class"]] = w
    assert wrong == {"2HYDRO": [("EX1", 10, 100)], "1TCC": [("TG", 40, 400)], "2TCC": [("TG", 40, 400)]}
    assert sum(len(bp.layout_for(c)["maxima_rows"]) for c in ("1CG", "4SOC", "1TCC")) >= 12


def test_the_four_last_pages_have_their_grid_for_a_new_state_model():
    """Lot 4h: 4SOC (two lines stop at the hatched cells) and Coupe-couture (lines drawn cell by cell) are measured."""
    pages = [p for p in bp.layouts()["pages"].values() if p["family"] == "SEM_MAXIMA"]
    assert all(bp.grid_ready(p) for p in pages), [p["classes"] for p in pages if not bp.grid_ready(p)]
    lines = _lines("4SOC")
    lines.insert(3, rs.Line("ENTREPRENEURIAT", "Entrepreneuriat", {"P1": 10, "P2": 10, "EX1": 20, "P3": 10, "P4": 10, "EX2": 20}))
    official = {l["course"]: (l["max"], l["exam"]) for l in PROG["4SOC"]}
    text = PdfReader(io.BytesIO(bp.bulletins_pdf("4SOC", lines, bp.SchoolHeader(), [bp.PupilBulletin(name="A", printable_columns=())],
                                                 "2026-2027", official))).pages[0].extract_text()
    assert "Entrepreneuriat" in text and "SOCIALE" in text
    _, derived = bp.rebuild_table(bp.layout_for("4SOC"), "4SOC", lines)
    assert derived["maxima_rows"] == []                       # the redrawn table prints the right maxima itself


def _plines(cls):
    from edusync.modules.pedagogy.domain.referential import load as _load
    labels = {c["code"]: c["label"] for c in _load().courses}
    return [rs.Line(l["course"], labels[l["course"]], dict(zip(rs.SIMPLE, l["max"])), calculable=l["calculable"], has_exam=l["exam"]) for l in PROG[cls]]


def test_a_new_weighting_on_a_primary_page_is_written_over_its_maxima():
    """Lot 4i: same courses, the State doubles Numération — the page is kept, its maxima rewritten (course, sous-total,
    « Maxima généraux »)."""
    import dataclasses
    lines = [dataclasses.replace(l, maxima={k: v * 2 for k, v in l.maxima.items()}) if l.course_code == "NUMERATION" else l for l in _plines("1PR")]
    official = {l["course"]: (l["max"], l["exam"]) for l in PROG["1PR"]}
    lay = bp.layout_for("1PR")
    assert bp.plan(lay, "1PR", lines, official) == "MAXIMA"
    wrong = {(p["cell"], p["n"], r) for p, r in bp.expected_maxima(lay, "1PR", lines) if p["n"] != r}
    assert ("MAX_P", 20, 40) in wrong and ("MAX_TG", 1320, 1560) in wrong and ("MAX_TG", 3360, 3600) in wrong   # course, sous-total, general
    assert not [p for p, r in bp.expected_maxima(lay, "1PR", _plines("1PR")) if p["n"] != r]                      # the official programme: nothing


def test_a_course_added_and_one_removed_redraw_the_domain_table_in_the_page_structure():
    """Lot 4i: the State adds Entrepreneuriat after Géométrie and removes Musique (7EB): it joins the mathematics
    sub-domain and its sous-total; Musique leaves; the titles stay."""
    lines = [l for l in _plines("7EB") if l.course_code != "MUSIQUE"]
    i = next(k for k, l in enumerate(lines) if l.course_code == "GEOMETRIE") + 1
    lines.insert(i, rs.Line("ENTREPRENEURIAT", "Entrepreneuriat", dict(zip(rs.SIMPLE, (10, 10, 20, 10, 10, 20, 0, 0, 0)))))
    official = {l["course"]: (l["max"], l["exam"]) for l in PROG["7EB"]}
    lay = bp.layout_for("7EB")
    assert bp.plan(lay, "7EB", lines, official) == "REBUILD"
    _, derived = bp.rebuild_skeleton(lay, "7EB", lines)
    codes = derived["courses"]["7EB"]
    assert "MUSIQUE" not in codes and codes.index("ENTREPRENEURIAT") == codes.index("GEOMETRIE") + 1
    assert "ENTREPRENEURIAT" in derived["subtotals"][0]["courses"] and len(derived["subtotals"]) == len(lay["subtotals"])
    assert all(a["y"] < b["y"] for a, b in zip(derived["rows"], derived["rows"][1:]))
    text = PdfReader(io.BytesIO(bp.bulletins_pdf("7EB", lines, bp.SchoolHeader(), [bp.PupilBulletin(name="A", printable_columns=())],
                                                 "2026-2027", official))).pages[0].extract_text()
    assert "Entrepreneuriat" in text and "DOMAINE DES SCIENCES" in text and all("Musique" not in r["label"] for r in derived["rows"])   # drawn rows


def test_every_primary_and_domain_class_survives_a_new_state_model():
    """Lot 4i: for each of the 11 classes, the State removes the last course and adds one — the bulletin prints."""
    for cls in ("1PR", "2PR", "3PR", "4PR", "5PR", "6PR", "7EB", "8EB", "1SC", "2SC", "3SC"):
        lines = _plines(cls)[:-1] + [rs.Line("ENTREPRENEURIAT", "Entrepreneuriat", dict(zip(rs.SIMPLE, (10, 10, 20, 10, 10, 20, 10, 10, 20))))]
        official = {l["course"]: (l["max"], l["exam"]) for l in PROG[cls]}
        pdf = bp.bulletins_pdf(cls, lines, bp.SchoolHeader(), [bp.PupilBulletin(name="A", printable_columns=())], "2026-2027", official)
        assert "Entrepreneuriat" in PdfReader(io.BytesIO(pdf)).pages[0].extract_text(), cls
