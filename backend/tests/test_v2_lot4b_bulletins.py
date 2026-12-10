"""V2 lot 4b — the official MINEDUC bulletin, filled (owner 2026-11-23: « des bulletins identiques aux vrais »).
tools/ci/pedagogy_results_postgres_integration.py proves the routes over real HTTP + PostgreSQL."""
import io
from pathlib import Path

from pypdf import PdfReader

from edusync.modules.pedagogy.application import bulletin_pdf as bp
from edusync.modules.pedagogy.domain import results as rs
from edusync.modules.pedagogy.domain.referential import load

ROOT = Path(__file__).resolve().parents[2]
REF = load()
PROG = {p["class"]: [l for l in sorted(p["lines"], key=lambda l: l["order"])] for p in REF.programmes}
SUMMARY = {"MAXIMA_GENERAUX", "TOTAUX", "POURCENTAGE", "PLACE", "APPLICATION", "CONDUITE"}


def _lines(cls):
    return [rs.Line(l["course"], l["course"], dict(zip(rs.SIMPLE, l["max"])), calculable=l["calculable"], has_exam=l["exam"]) for l in PROG[cls]]


def test_every_humanities_page_maps_each_official_row_to_one_course_of_the_programme():
    pages = bp.layouts()["pages"]
    humanities = [c for c in PROG if not c.endswith("PR") and c not in ("7EB", "8EB") and not c.endswith("SC")]
    covered = {c for p in pages.values() for c in p["classes"]}
    assert set(humanities) <= covered | {"4SC"}, sorted(set(humanities) - covered)        # 4SC: page awaited (owner)
    for key, page in pages.items():
        assert (bp.ROOT / page["file"]).exists(), key
        if page["family"] != "SEM_MAXIMA":
            continue                                                                     # primary: test_v2_lot4d
        assert list(page["columns"]) == list(bp.SEMESTER_COLUMNS), key
        xs = list(page["columns"].values())
        assert xs == sorted(xs) and xs[0] > 120 and xs[-1] < page["size"][0], key            # left to right, inside the page
        assert set(page["summary"]) == SUMMARY, key
        ys = [r["y"] for r in page["rows"]]
        assert ys == sorted(ys) and ys[-1] < page["summary"]["MAXIMA_GENERAUX"], key
        for cls in page["classes"]:
            assert page["courses"][cls] == [l["course"] for l in PROG[cls]], (key, cls)       # same courses, same order
            assert len(page["rows"]) == len(PROG[cls]), (key, cls)


def test_one_official_page_per_pupil_each_with_its_own_values_only():
    lines = _lines("1CG")
    pupils = [bp.PupilBulletin(name=f"ELEVE{n}", marks={l.course_code: {"P1": 5 + n} for l in lines}) for n in range(3)]
    pages = PdfReader(io.BytesIO(bp.bulletins_pdf("1CG", lines, bp.SchoolHeader(name="Ecole Test"), pupils))).pages
    texts = [p.extract_text() for p in pages]
    assert len(pages) == 3
    for n, text in enumerate(texts):
        assert f"ELEVE{n}" in text and sum(f"ELEVE{k}" in text for k in range(3)) == 1           # never two pupils on one page
        assert "REPUBLIQUE DEMOCRATIQUE DU CONGO" in text and "COMMERCIALE" in text            # the real official page


def test_values_follow_the_parent_rules_total_only_when_complete_failures_red_nc_written():
    lines = _lines("1CG")
    full = {l.course_code: {"P1": l.maxima["P1"] // 2 - 1, "P2": l.maxima["P2"], "EX1": (l.maxima["EX1"] or 0)} for l in lines}
    for m in full.values():
        if not m["EX1"]:
            m.pop("EX1")
    gap = {k: dict(v) for k, v in full.items()}; gap["DROIT"].pop("P2")                       # one blank in the 2nd period
    r_full = rs.class_results(lines, "SEMESTRIEL", "TOT_S1", [{"student_id": "a", "name": "A"}], {"a": full})[0]
    r_gap = rs.class_results(lines, "SEMESTRIEL", "TOT_S1", [{"student_id": "b", "name": "B"}], {"b": gap})[0]
    assert r_full.status == "CLASSE" and r_gap.status == "NON_CLASSE" and r_gap.missing == ["DROIT"]
    pdf = bp.bulletins_pdf("1CG", lines, bp.SchoolHeader(name="E"), [
        bp.PupilBulletin(name="PLEIN", marks=full, column_results={"TOT_S1": r_full}, participants=2),
        bp.PupilBulletin(name="TROU", marks=gap, column_results={"TOT_S1": r_gap}, participants=2)])
    pages = PdfReader(io.BytesIO(pdf)).pages
    assert str(r_full.total) in pages[0].extract_text().split()
    assert "N.C." in pages[1].extract_text() and str(r_full.total) not in pages[1].extract_text().split()
    stream = pages[0].get_contents().get_data().decode("latin-1")
    assert ".752941 0 0 rg" in stream                                                         # P1 under half: written in red
