"""V2 lot 4c — the bulletin is the NATIONAL model (owner 2026-11-26: « les bulletins sont de même modèle pour tout le pays,
une école n'a pas son modèle propre ; l'année scolaire doit être l'année scolaire en cours ; le MAXIMA GÉNÉRAUX s'écrit
toujours en rouge »). tools/ci/pedagogy_calendar_programmes_postgres_integration.py proves the lock over HTTP + PostgreSQL."""
import io
import json
from pathlib import Path

from pypdf import PdfReader

from edusync.modules.pedagogy.application import bulletin_pdf as bp
from edusync.modules.pedagogy.domain import results as rs
from edusync.modules.pedagogy.domain.referential import load

ROOT = Path(__file__).resolve().parents[2]
REF = load()
PROG = {p["class"]: sorted(p["lines"], key=lambda l: l["order"]) for p in REF.programmes}


def _lines(cls):
    return [rs.Line(l["course"], l["course"], dict(zip(rs.SIMPLE, l["max"])), calculable=l["calculable"], has_exam=l["exam"]) for l in PROG[cls]]


def test_every_official_page_knows_where_its_school_year_is_printed():
    for key, page in bp.layouts()["pages"].items():
        z = page["year"]
        assert z["x0"] < z["x1"] < page["size"][0] and z["y0"] < z["baseline"] <= z["y1"] < page["summary"].get("MAXIMA_GENERAUX", page["summary"].get("GENERAL")), key
        assert z["font"] in bp.YEAR_FONT and 9 <= z["size"] <= 13 and len(z["bg"]) == 3, key


def test_the_year_in_progress_and_red_general_maxima_are_written():
    assert bp.year_text("2026-2027") == "2026 - 2027" and bp.year_text("2026 – 2027") == "2026 - 2027"
    pdf = bp.bulletins_pdf("1CG", _lines("1CG"), bp.SchoolHeader(name="E"), [bp.PupilBulletin(name="X")], "2026-2027")
    page = PdfReader(io.BytesIO(pdf)).pages[0]
    assert "2026 - 2027" in page.extract_text()
    overlay = bp._overlay(bp.layout_for("1CG"), "1CG", _lines("1CG"), bp.SchoolHeader(), bp.PupilBulletin(name="X"), "2026-2027")
    stream = PdfReader(io.BytesIO(overlay)).pages[0].get_contents().get_data().decode("latin-1")
    general = stream[stream.index("(480)") - 160: stream.index("(480)")]                # 1CG: 480 points per period
    assert ".752941 0 0 rg" in general                                                     # MAXIMA GÉNÉRAUX in red


def test_a_class_with_an_official_programme_follows_the_national_model():
    api = (ROOT / "backend/src/edusync/modules/pedagogy/api/programmes.py").read_text(encoding="utf-8")
    assert api.count("raise HTTPException(409, NATIONAL_MODEL)") == 2                       # no draft, no change
    assert "change=False" in api and '"national_model": bool(official)' in api              # an old draft can be discarded
    screen = (ROOT / "frontend/src/pedagogy_programmes.tsx").read_text(encoding="utf-8")
    assert "Modèle national du bulletin" in screen and "Ajuster avant" not in screen


def _official(cls):
    return {l["course"]: (l["max"], l["exam"]) for l in PROG[cls]}


def test_an_unchanged_programme_prints_the_official_page_as_it_is_for_every_class():
    for key, page in bp.layouts()["pages"].items():
        for cls in page["classes"]:
            assert bp.same_as_page(bp.layout_for(cls), cls, _lines(cls), _official(cls)), (key, cls)
    ready = [k for k, p in bp.layouts()["pages"].items() if bp.grid_ready(p)]
    assert len(ready) >= 106, len(ready)                              # lot 4h: 4SOC and Coupe-couture measured too


def test_a_new_state_model_rebuilds_only_the_course_table():
    lines = _lines("1CG")
    changed = [rs.Line(l.course_code, l.label, {**l.maxima, "P1": 20, "P2": 20, "EX1": 40, "P3": 20, "P4": 20, "EX2": 40}, has_exam=True)
               if l.course_code == "DROIT" else l for l in lines]
    changed.append(rs.Line("ENTREPRENEURIAT", "Entrepreneuriat", {k: v for k, v in zip(rs.SIMPLE, (20, 20, 40, 20, 20, 40, 0, 0, 0))}))
    assert not bp.same_as_page(bp.layout_for("1CG"), "1CG", changed, _official("1CG"))
    table, derived = bp.rebuild_table(bp.layout_for("1CG"), "1CG", changed)
    assert len(derived["rows"]) == len(changed) and derived["courses"]["1CG"][-1] == "ENTREPRENEURIAT"
    assert all(a["y"] < b["y"] for a, b in zip(derived["rows"], derived["rows"][1:]))
    pdf = bp.bulletins_pdf("1CG", changed, bp.SchoolHeader(name="E"), [bp.PupilBulletin(name="X")], "2026-2027", _official("1CG"))
    text = PdfReader(io.BytesIO(pdf)).pages[0].extract_text()
    assert "Entrepreneuriat" in text and "REPUBLIQUE DEMOCRATIQUE DU CONGO" in text and "2026 - 2027" in text
    try:
        bp.bulletins_pdf("7EB", _lines("7EB")[:-1], bp.SchoolHeader(), [bp.PupilBulletin(name="X")], "2026-2027", _official("7EB"))
        raise AssertionError("a page that cannot be redrawn yet (domains, primary) must refuse a rebuilt bulletin")
    except bp.BulletinError as exc:
        assert "mesurée" in str(exc)
