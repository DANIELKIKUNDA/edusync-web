"""The OFFICIAL bulletin, filled (V2 lot 4b, owner 2026-11-23: « à la fin le système doit produire des bulletins
identiques aux vrais bulletins … ils seront utilisés comme archives et l'enseignant va les utiliser pour remplir les
bulletins cartonnés de l'État »).

The page is the real MINEDUC 2024-2025 page of the class (reference/bulletins/MINEDUC-2024-2025: the official sources
of the parent project); EduSync only writes the values in its cells, at the positions measured on that very page
(layouts.json). Nothing of the form is redrawn, so the archive is the bulletin itself, every value at the place the
teacher copies it on the cardboard one. Like the parent project (BulletinPdfOverlayRendererService) but with the page
of each class instead of a neutralised family background, every column filled and the cells measured, not estimated.

The values come from domain.results (parent rules): a total only when every mark of it is there (owner 2026-11-23),
failures in red, application = mention of the period's percentage, conduct = the computed points licence."""
from __future__ import annotations

import json
import statistics
from dataclasses import dataclass, field
from functools import lru_cache
from io import BytesIO
from pathlib import Path

from pypdf import PdfReader, PdfWriter
from reportlab.lib import colors
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

from edusync.modules.pedagogy.domain import results as rs

ROOT = Path(__file__).resolve().parents[1] / "reference" / "bulletins" / "MINEDUC-2024-2025"
INK = colors.HexColor("#14286E")             # dark blue: the written values stand apart from the printed form
RED = colors.HexColor("#C00000")
VALUE_FONT, NAME_FONT = "Times-Bold", "Times-Bold"
SEMESTER_COLUMNS = ("P1", "P2", "EX1", "TOT_S1", "P3", "P4", "EX2", "TOT_S2", "TG")
TRIMESTER_COLUMNS = ("P1", "P2", "EX1", "TOT_T1", "P3", "P4", "EX2", "TOT_T2", "P5", "P6", "EX3", "TOT_T3", "TG")
FAMILIES = {"SEM_MAXIMA": "SEMESTRIEL", "PRI_TRIM": "TRIMESTRIEL", "SEM_DOMAINS": "SEMESTRIEL"}
PRIMARY_MAX = {"MAX_P": "P1", "MAX_EX1": "EX1", "MAX_T1": "TOT_T1", "MAX_EX2": "EX2", "MAX_T2": "TOT_T2", "MAX_EX3": "EX3", "MAX_T3": "TOT_T3",
               "MAX_TG": "TG"}
DOMAIN_MAX = {"MAX_P1": "P1", "MAX_EX1": "EX1", "MAX_S1": "TOT_S1", "MAX_P3": "P3", "MAX_EX2": "EX2", "MAX_S2": "TOT_S2", "MAX_TG": "TG"}
TOTALS = ("TOT_S1", "TOT_S2", "TOT_T1", "TOT_T2", "TOT_T3", "TG")


_CARLITO = Path(__file__).resolve().parents[1] / "reference" / "fonts" / "Carlito-Bold.ttf"
if "Carlito-Bold" not in pdfmetrics.getRegisteredFontNames():
    pdfmetrics.registerFont(TTFont("Carlito-Bold", str(_CARLITO)))
YEAR_FONT = {"TIMES": "Times-Bold", "CALIBRI": "Carlito-Bold"}      # the font of the model's title, metric twins


def year_text(label: str) -> str:
    """« 2026-2027 » → « 2026 - 2027 », the way the official title writes it."""
    parts = [x.strip() for x in label.replace("–", "-").split("-") if x.strip()]
    return " - ".join(parts) if len(parts) == 2 else label


class BulletinError(ValueError):
    pass


@lru_cache(maxsize=1)
def layouts() -> dict:
    return json.loads((ROOT / "layouts.json").read_text(encoding="utf-8"))


@lru_cache(maxsize=8)
def _reader(file: str) -> PdfReader:
    return PdfReader(str(ROOT / file))


def layout_for(ref_class_code: str) -> dict | None:
    for key, page in layouts()["pages"].items():
        if ref_class_code in page["classes"]:
            return {"key": key, **page}
    return None


@dataclass
class PupilBulletin:
    """Everything written on one bulletin. marks[course][P1…EX3] = value (a missing mark is absent);
    column_results[column] = the pupil's PupilResult for that column; conduct[P1…] = mention."""
    name: str
    sex: str = ""
    birth_place: str = ""
    birth_date: str = ""
    class_label: str = ""
    national_id: str = ""
    permanent_number: str = ""
    marks: dict[str, dict[str, int]] = field(default_factory=dict)
    column_results: dict[str, rs.PupilResult] = field(default_factory=dict)
    participants: int = 0
    # owner 2026-11-26: « pour le nombre d'élèves pour la place on compte seulement les élèves classés » — per column
    classified: dict[str, int] = field(default_factory=dict)
    conduct: dict[str, str] = field(default_factory=dict)
    printable_columns: tuple[str, ...] = SEMESTER_COLUMNS     # the columns already reached in the year
    # end of the year (V2, owner 2026-11-28) — the State's page: « EXAMEN DE REPÊCHAGE  % | SIGN. PROF. », the line
    # « L'élève ne pourra passer … un examen de repêchage en ……… », « passe / double » and « (1) Biffer la mention inutile »
    repechage: dict[str, int] = field(default_factory=dict)  # course → % obtained at the repêchage (the professor signs by hand)
    repechage_courses: list[str] = field(default_factory=list)  # written after « examen de repêchage en »
    decision: str = ""                                        # "" nothing decided | REPECHAGE (waiting) | PASSE | DOUBLE
    # the « EXAMEN D'ETAT » frame of the 4e (owner 2026-12-14): the E13 of the pupil — points obtained / general maximum of
    # the year on the « MEC » row, the same % as the fiche E13 — and the code of the centre typed once for the class
    exetat: tuple[int, int, int] | None = None                 # (points, maximum, percent) once the E13 is applied
    centre_code: str = ""

    def ranked(self, column: str) -> int:
        """The number after the place: the pupils CLASSÉS in that column (non classés and abandons not counted)."""
        return self.classified.get(column, self.participants)


@dataclass
class SchoolHeader:
    name: str = ""
    city: str = ""
    commune: str = ""
    educational_province: str = ""
    code: str = ""


def _page_patch(c: canvas.Canvas, H: float, layout: dict) -> None:
    """A page built from another official page of the same shape (owner 2026-11-28: the 4e scientifique, photo of the
    State's bulletin, on the 3e's page): the parts that differ, drawn once over the page — fills, lines, boxes, words."""
    for op in layout.get("page_patch") or []:
        kind = op["op"]
        if kind == "fill":
            x0, y0, x1, y1 = op["box"]
            c.setFillColorRGB(*[v / 255 for v in op.get("rgb", (255, 255, 255))])
            c.rect(x0, H - y1, x1 - x0, y1 - y0, stroke=0, fill=1)
        elif kind == "rect":
            x0, y0, x1, y1 = op["box"]
            c.setStrokeColor(colors.black); c.setLineWidth(op.get("w", .75))
            c.rect(x0, H - y1, x1 - x0, y1 - y0, stroke=1, fill=0)
        elif kind == "line":
            c.setStrokeColor(colors.black); c.setLineWidth(op.get("w", .75))
            c.line(op["from"][0], H - op["from"][1], op["to"][0], H - op["to"][1])
        elif kind == "text":
            c.setFillColor(colors.black); c.setFont(op.get("font", "Times-Roman"), op.get("size", 7.5))
            draw = {"left": c.drawString, "center": c.drawCentredString, "right": c.drawRightString}[op.get("align", "left")]
            draw(op["x"], H - op["y"], op["text"])


def label_fixes(layout: dict) -> dict[str, str]:
    """Course names the State misprinted on a page (owner 2026-11-28: the 3e scientifique page repeats « Sociologie
    africaine » of the 2e — the course is « Esthétique »): course code → the right name."""
    return dict(layout.get("label_fixes") or {})


def _fix_labels(c: canvas.Canvas, H: float, layout: dict, ref_class: str) -> None:
    """The misprinted name covered with the page's white and written right, in the page's style."""
    fixes = label_fixes(layout)
    if not fixes:
        return
    sk, g = layout.get("skeleton") or {}, layout.get("grid") or {}
    left = sk.get("left", g.get("left"))
    edge = (sk.get("bounds") or g.get("vlines") or [None])[0]
    if left is None or edge is None:
        return
    for row, code in zip(layout["rows"], layout["courses"].get(ref_class, [])):
        if code in fixes:
            c.setFillColor(colors.white)
            c.rect(left + 1.2, H - row["y"] - 2.4, edge - left - 2.4, 9.6, stroke=0, fill=1)
            c.setFillColor(colors.black)
            c.setFont("Times-Roman", _fit(c, fixes[code], "Times-Roman", 8.5, edge - left - 6))
            c.drawString(left + 3, H - row["y"], fixes[code])


def rep_percent_x(layout: dict) -> float | None:
    """The middle of the « % » cell of the repêchage column (None: the page has no repêchage column)."""
    rp = (layout.get("grid") or {}).get("rep")
    if rp and rp.get("inner"):
        return (rp["x0"] + rp["inner"][0]) / 2
    rp = (layout.get("skeleton") or {}).get("rep")
    if rp and len(rp.get("inner", [])) >= 2:
        return sum(rp["inner"][:2]) / 2
    return layout.get("rep_percent")                         # measured on the printed « % » (pages whose grid is not measured)


def _decision(c: canvas.Canvas, H: float, layout: dict, pupil: "PupilBulletin") -> None:
    """The end of the year on the page: the courses of the repêchage on the dotted line, the useless mentions struck
    (« (1) Biffer la mention inutile »). Nothing on the 4e pages (Examen d'État: see _exetat) nor before the deliberation."""
    foot = layout.get("footer") or {}
    if layout.get("finalist") or not pupil.decision or not foot:
        return
    c.setStrokeColor(INK); c.setLineWidth(.9)

    def strike(key: str) -> None:
        if key in foot:
            x0, x1, y = foot[key]
            c.line(x0 - 1, H - y, x1 + 1, H - y)
    went = bool(pupil.repechage_courses) and "rep_slots" in foot
    if went:
        text = ", ".join(pupil.repechage_courses)
        # owner 2026-11-28: « les cours doivent être mentionnés … totalement visibles en gras », séparés par une virgule
        for size in (9.5, 9, 8.5, 8, 7.5, 7, 6.5, 6, 5.5):  # smaller rather than a course left out
            placed, words = [], text.split(" ")
            for x0, x1, base in foot["rep_slots"]:
                line: list[str] = []
                while words and c.stringWidth(" ".join(line + words[:1]), NAME_FONT, size) <= x1 - x0 - 4:
                    line.append(words.pop(0))
                if line:
                    placed.append((x0, base, " ".join(line)))
            if not words:
                break
        for x0, base, line_text in placed:                  # a white band: the dots never run through the courses
            c.setFillColor(colors.white)
            c.rect(x0 + .5, H - base - .6, c.stringWidth(line_text, NAME_FONT, size) + 3, size + 1.2, stroke=0, fill=1)
            c.setFillColor(INK); c.setFont(NAME_FONT, size)
            c.drawString(x0 + 2, H - base + 1.2, line_text)
    # owner 2026-12-14: the line « L'élève ne pourra passer … examen de repêchage en » is never struck, even when empty
    if pupil.decision == "PASSE":
        strike("double_line"); strike("double_box")
    elif pupil.decision == "DOUBLE":
        strike("passe_line"); strike("passe_box")
    elif pupil.decision == "REPECHAGE":                     # waiting for the 2nd deliberation: neither passe nor double yet
        strike("passe_line"); strike("double_line")


def _exetat(c: canvas.Canvas, H: float, layout: dict, pupil: "PupilBulletin", put) -> None:
    """The « EXAMEN D'ETAT » frame of the 4e pages (owner 2026-12-14): « MEC » row = points obtained | general maximum,
    « % » row = the percentage of the fiche E13; the code of the centre in its boxes (or under its words)."""
    ex = layout.get("exetat")
    if not (layout.get("finalist") and ex):
        return
    if pupil.exetat:
        points, maximum, percent = pupil.exetat
        if ex.get("max_printed"):                              # a maximum printed on the model: ours replaces it
            x0, y0, x1, y1 = ex["max_printed"]
            c.setFillColor(colors.white); c.rect(x0 - .5, H - y1 - .8, x1 - x0 + 1, y1 - y0 + 1.6, stroke=0, fill=1)
        put(ex["points_x"], ex["mec_y"], str(points), 8.5)
        # the white MAX cell is the one of the row under the heads (« % » comes first on some models, 4e électricité)
        put(ex["max_x"], min(ex["mec_y"], ex.get("pct_y", ex["mec_y"])), str(maximum), 8.5)
        if "pct_y" in ex:
            put(ex["points_x"], ex["pct_y"], str(percent), 8.5, RED if percent < 50 else INK)
    code = pupil.centre_code.replace(" ", "")
    if code and ex.get("code"):
        box = ex["code"]
        if len(code) <= len(box["centers"]):
            for x, ch in zip(box["centers"], code):
                put(x, box["y"], ch, 9)
        else:                                                  # longer than the boxes: written across them, never cut
            left, right = box["centers"][0], box["centers"][-1]
            put((left + right) / 2, box["y"], code, _fit(c, code, VALUE_FONT, 9, right - left + 10))
    elif code and ex.get("code_line"):
        put(ex["code_line"][0] + 1, ex["code_line"][1], code, 9, align="left")


def _fit(c: canvas.Canvas, text: str, font: str, size: float, width: float) -> float:
    while size > 6 and c.stringWidth(text, font, size) > width:
        size -= .25
    return size


def _overlay(layout: dict, ref_class: str, lines: list[rs.Line], school: SchoolHeader, pupil: PupilBulletin, year_label: str = "") -> bytes:
    W, H = layout["size"]
    buf = BytesIO()
    c = canvas.Canvas(buf, pagesize=(W, H))
    # the school year is the year in progress, never the year printed on the model (owner 2026-11-26)
    zone = layout.get("year")
    if zone and year_label:
        c.setFillColorRGB(*[v / 255 for v in zone.get("bg", (255, 255, 255))])   # the band colour of the title (grey on some models)
        c.rect(zone["x0"], H - zone["y1"], zone["x1"] - zone["x0"], zone["y1"] - zone["y0"], stroke=0, fill=1)
        font = YEAR_FONT.get(zone["font"], "Times-Bold")
        c.setFillColor(colors.black); c.setFont(font, zone["size"])
        c.drawString(zone["x0"] + 1.2, H - zone["baseline"], year_text(year_label))
    _page_patch(c, H, layout)
    _correct_printed_maxima(c, H, layout, ref_class, lines)
    _fix_labels(c, H, layout, ref_class)

    def put(x: float, y: float, text: str, size: float = 8.5, color=INK, align: str = "center", font: str = VALUE_FONT) -> None:
        if not text:
            return
        c.setFillColor(color); c.setFont(font, size)
        {"center": c.drawCentredString, "left": c.drawString, "right": c.drawRightString}[align](x, H - y, text)

    f = layout["fields"]
    for key, value, room in (("province", school.educational_province, 230), ("ville", school.city, 150), ("commune", school.commune, 120),
                             ("ecole", school.name, 175), ("eleve", pupil.name, 190), ("sexe", pupil.sex, 18), ("classe", pupil.class_label, 200)):
        if key in f and value:
            put(f[key]["x"] + 1.5, f[key]["y"] - .4, value, _fit(c, value, NAME_FONT, 9, room), align="left", font=NAME_FONT)
    if "ne_a" in f:
        born = pupil.birth_place if "ne_le" in f else ", le ".join(x for x in (pupil.birth_place, pupil.birth_date) if x)
        put(f["ne_a"]["x"] + 1.5, f["ne_a"]["y"] - .4, born, _fit(c, born, NAME_FONT, 9, 150), align="left", font=NAME_FONT)
    if "ne_le" in f:
        parts, slashes = pupil.birth_date.split("/"), f["ne_le"].get("slashes")
        if slashes and len(parts) == 3:
            # the State prints « LE …/…/… »: day, month and year each in their own gap, never over the slashes
            y = f["ne_le"]["y"] - .4
            put((f["ne_le"]["x"] + slashes[0]) / 2 + 1, y, parts[0], 8.5)
            put(sum(slashes) / 2, y, parts[1], 8.5)
            put(slashes[1] + 2.5, y, parts[2], 8.5, align="left")
        else:
            put(f["ne_le"]["x"] + 1, f["ne_le"]["y"] - .4, pupil.birth_date, 8.5, align="left")
    for key, value in (("id", pupil.national_id), ("perm", pupil.permanent_number), ("code", school.code)):
        box = layout["boxes"].get(key)
        if box and box.get("y") and value:
            for x, ch in zip(box["centers"], value.replace(" ", "")):
                put(x, box["y"], ch, 9)

    if layout["family"] == "PRI_TRIM":
        _primary_values(layout, ref_class, lines, pupil, put)
        _decision(c, H, layout, pupil)
        c.showPage(); c.save()
        return buf.getvalue()
    if layout["family"] == "SEM_DOMAINS":
        _subtotals(layout, lines, pupil, put, "SEMESTRIEL", SEMESTER_COLUMNS, 8.5)

    cols = layout["columns"]
    order = layout["courses"][ref_class]
    rep_x = rep_percent_x(layout)
    by_code = {line.course_code: line for line in lines}
    for row, code in zip(layout["rows"], order):
        line = by_code.get(code)
        if line is None:
            continue                                            # a course the school removed: the official row stays empty
        mk = pupil.marks.get(code, {})
        for col in SEMESTER_COLUMNS:
            if col not in pupil.printable_columns:
                continue
            value, maximum = rs.course_cell(line, "SEMESTRIEL", col, mk)
            if value is not None:
                put(cols[col], row["y"] - .3, str(value), 8.5, RED if rs.is_red(value, maximum) else INK)
        if code in pupil.repechage and rep_x is not None:   # by law: under 50 % at a repêchage, the pupil has failed
            put(rep_x, row["y"] - .3, str(pupil.repechage[code]), 8.5, RED if pupil.repechage[code] < 50 else INK)

    s = layout["summary"]
    if layout["family"] == "SEM_DOMAINS":
        for max_col, col in DOMAIN_MAX.items():
            _, general_max, _ = rs.pupil_column(lines, "SEMESTRIEL", col, {})
            put(layout["max_columns"][max_col], s["MAXIMA_GENERAUX"] - .3, str(general_max) if general_max else "", 8.5, RED)
    for col in SEMESTER_COLUMNS:
        x = cols[col]
        _, general_max, _ = rs.pupil_column(lines, "SEMESTRIEL", col, {})
        # owner 2026-11-26: « le maximum général, on l'écrit toujours en rouge »
        if layout["family"] == "SEM_MAXIMA":
            put(x, s["MAXIMA_GENERAUX"] - .3, str(general_max) if general_max else "", 8.5, RED)
        if col not in pupil.printable_columns:
            continue
        r = pupil.column_results.get(col)
        if r is None:
            continue
        if r.status == "CLASSE":
            put(x, s["TOTAUX"] - .3, str(r.total), 8.5, RED if rs.is_red(r.total, r.maximum) else INK)
            put(x, s["POURCENTAGE"] - .3, rs.show_percent(r.percent), 8.5, INK if r.success else RED)
            slash = min(layout["slashes"], key=lambda v: abs(v - x)) if layout["slashes"] else None
            if slash is not None and abs(slash - x) < 18:
                put(slash - 1.8, s["PLACE"] - .3, str(r.place), 8, align="right")
                put(slash + 1.8, s["PLACE"] - .3, str(pupil.ranked(col)), 8, align="left")
            else:
                put(x, s["PLACE"] - .3, f"{r.place}/{pupil.ranked(col)}", 8)
        elif r.status == "NON_CLASSE":
            put(x, s["PLACE"] - .3, "N.C.", 7.5, RED)
        if col in ("P1", "P2", "P3", "P4"):
            put(x, s["APPLICATION"] - .3, rs.application(r, col), 8.5)
            put(x, s["CONDUITE"] - .3, pupil.conduct.get(col, ""), 8.5)
    _decision(c, H, layout, pupil)
    _exetat(c, H, layout, pupil, put)
    c.showPage(); c.save()
    return buf.getvalue()


def expected_maxima(layout: dict, ref_class: str, lines: list[rs.Line]) -> list[tuple[dict, int]]:
    """Each maximum the State prints on a course or sous-total row (domain pages) with the maximum of the programme:
    a printed maximum that differs is a misprint of the model (owner 2026-11-26, 3SC: « l'examen est toujours le double
    de la période »)."""
    by_code = {line.course_code: line for line in lines}
    out = []
    # lot 4i: the primary pages too (the State's new weighting is then simply written over the page's maxima)
    cells, structure = (PRIMARY_MAX, "TRIMESTRIEL") if layout["family"] == "PRI_TRIM" else (DOMAIN_MAX, "SEMESTRIEL")

    def maximum(members: list[rs.Line], cell: str) -> int:
        return sum(rs.course_cell(m, structure, cells[cell], {})[1] for m in members)
    for row, code in zip(layout["rows"], layout["courses"].get(ref_class, [])):
        if code in by_code:
            out += [(p, maximum([by_code[code]], p["cell"])) for p in row.get("printed", []) if p["cell"] in cells]
    for sub in layout.get("subtotals", []):
        members = [by_code[c] for c in sub["courses"] if c in by_code]
        if members:
            out += [(p, maximum(members, p["cell"])) for p in sub.get("printed", []) if p["cell"] in cells]
    for p in layout.get("general_printed", []):                  # the primary page prints its « Maxima généraux »
        if p["cell"] in cells:
            out.append((p, rs.pupil_column(lines, structure, cells[p["cell"]], {})[1]))
    # humanities pages (lot 4h): the « MAXIMA » row of each group of courses — 2HYDRO prints an exam of 10 for 100, the
    # Coupe-couture page a TG of 40 for 400
    for row in layout.get("maxima_rows", []):
        first = next((by_code[c] for c in row["courses"] if c in by_code), None)
        if first is not None:
            out += [(p, rs.course_cell(first, "SEMESTRIEL", p["cell"], {})[1]) for p in row["printed"] if p["cell"] in SEMESTER_COLUMNS]
    return out


def _correct_printed_maxima(c, H: float, layout: dict, ref_class: str, lines: list[rs.Line]) -> None:
    """Cover a wrong printed maximum with the colour around it and write the right one, same place, same height."""
    for printed, right in expected_maxima(layout, ref_class, lines):
        if printed["n"] == right:
            continue
        x0, y0, x1, y1 = printed["box"]
        c.setFillColorRGB(*[v / 255 for v in printed["bg"]])
        c.rect(x0 - .8, H - y1 - .8, x1 - x0 + 1.6, y1 - y0 + 1.6, stroke=0, fill=1)
        bold = printed.get("ink", 0) >= 2.75                     # stroke width measured on the page: the State's bold maxima
        c.setFillColor(colors.black); c.setFont("Times-Bold" if bold else "Times-Roman", round((y1 - y0) / .662, 1))
        c.drawCentredString((x0 + x1) / 2, H - y1, str(right))


def _subtotals(layout: dict, lines: list[rs.Line], pupil: PupilBulletin, put, structure: str, columns: tuple[str, ...], size: float) -> None:
    """The « Sous-total » rows of the official page: the sum of the courses of the group, only when every mark is there."""
    by_code = {line.course_code: line for line in lines}
    cols = layout["columns"]
    for sub in layout.get("subtotals", []):
        members = [by_code[c] for c in sub["courses"] if c in by_code]
        for col in columns:
            if col not in pupil.printable_columns:
                continue
            cells = [rs.course_cell(m, structure, col, pupil.marks.get(m.course_code, {})) for m in members]
            cells = [cell for cell in cells if cell[1] > 0]
            if cells and all(v is not None for v, _ in cells):
                total, maximum = sum(v for v, _ in cells), sum(m for _, m in cells)
                put(cols[col], sub["y"] - .3, str(total), size, RED if rs.is_red(total, maximum) else INK)


def _primary_values(layout: dict, ref_class: str, lines: list[rs.Line], pupil: PupilBulletin, put) -> None:
    """Primary bulletin (degré élémentaire, moyen, terminal — lot 4d): three trimesters, the State prints every maximum;
    EduSync writes the points of each period, exam, trimester and year, the sous-totals of each group of courses, the
    pupil's totals on the « Maxima généraux » row (the model has no « TOTAUX » row), then percentage, place, number of
    pupils, application and conduct. A total — course, sous-total or general — only when every mark of it is there."""
    cols, s = layout["columns"], layout["summary"]
    by_code = {line.course_code: line for line in lines}
    printable = [c for c in TRIMESTER_COLUMNS if c in pupil.printable_columns]
    for row, code in zip(layout["rows"], layout["courses"][ref_class]):
        line = by_code.get(code)
        if line is None:
            continue
        mk = pupil.marks.get(code, {})
        for col in printable:
            value, maximum = rs.course_cell(line, "TRIMESTRIEL", col, mk)
            if value is not None:
                put(cols[col], row["y"] - .3, str(value), 8, RED if rs.is_red(value, maximum) else INK)
    _subtotals(layout, lines, pupil, put, "TRIMESTRIEL", TRIMESTER_COLUMNS, 8)
    for col in printable:
        x = cols[col]
        r = pupil.column_results.get(col)
        if r is None:
            continue
        if r.status == "CLASSE":
            put(x, s["GENERAL"] - .3, str(r.total), 7.5, RED if rs.is_red(r.total, r.maximum) else INK)
            put(x, s["POURCENTAGE"] - .3, rs.show_percent(r.percent), 7.2, INK if r.success else RED)
            put(x, s["PLACE"] - .3, str(r.place), 7.5)
        elif r.status == "NON_CLASSE":
            put(x, s["PLACE"] - .3, "N.C.", 7, RED)
        if r.status != "ABANDON":
            put(x, s["NBRE"] - .3, str(pupil.ranked(col)), 7.5)
        # owner 2026-11-26: on the primary page application and conduct exist under every column
        put(x, s["APPLICATION"] - .3, rs.application(r, col, every_column=True), 7.5)
        put(x, s["CONDUITE"] - .3, pupil.conduct.get(col, ""), 7.5)


# ---------------------------------------------------------------- lot 4c: the State's new model, the table rebuilt
def grid_ready(layout: dict) -> bool:
    g = layout.get("grid") or {}
    if any(g.get(k) is None for k in ("top", "bottom", "left", "right", "pitch")):
        return False
    return len(g.get("vlines", [])) >= 9 and g["bottom"] > g["top"]


def same_as_page(layout: dict, ref_class: str, lines: list[rs.Line], official: dict[str, tuple[list[int], bool]]) -> bool:
    """The class programme is the one printed on the page (same courses, order, maxima, exam): the page is used as it is."""
    if [line.course_code for line in lines] != layout["courses"].get(ref_class, []):
        return False
    return all(official.get(line.course_code) == ([line.maxima.get(k, 0) for k in rs.SIMPLE], line.has_exam) for line in lines)


def plan(layout: dict, ref_class: str, lines: list[rs.Line], official: dict | None) -> str:
    """How the class's bulletin is printed: AS_IS (the official page), MAXIMA (lot 4i, primary / domain pages: same courses,
    the State's new maxima written over the page's), REBUILD (the course table redrawn) or IMPOSSIBLE (not measured yet)."""
    if official is None or same_as_page(layout, ref_class, lines, official):
        return "AS_IS"
    if layout["family"] in ("PRI_TRIM", "SEM_DOMAINS") and [line.course_code for line in lines] == layout["courses"].get(ref_class, []):
        return "MAXIMA"
    if layout["family"] == "SEM_MAXIMA" and grid_ready(layout):
        return "REBUILD"
    if layout["family"] in ("PRI_TRIM", "SEM_DOMAINS") and layout.get("skeleton"):
        return "REBUILD"                                    # lot 4i: the page's own structure, redrawn
    return "IMPOSSIBLE"


def _watermark(layout: dict):
    """The watermark of the page (the opaque image under the table), to put it back under the rebuilt rows."""
    box = (layout.get("grid") or {}).get("watermark")
    if not box:
        return None
    w, h = box[2] - box[0], box[3] - box[1]
    best = None
    for im in _reader(layout["file"]).pages[layout["page"] - 1].images:
        try:
            pil = im.image
        except Exception:                                   # noqa: BLE001 — an unreadable image is simply not used
            continue
        if pil is None or pil.size[0] < 200:
            continue
        score = abs(pil.size[0] / pil.size[1] - w / h)
        if best is None or score < best[0]:
            best = (score, pil)
    return best[1] if best and best[0] < .05 else None


def rebuild_table(layout: dict, ref_class: str, lines: list[rs.Line]) -> tuple[bytes, dict]:
    """Owner 2026-11-26: the State changed the bulletin (weighting, order, a course added) — EduSync keeps the whole
    official frame of the page it knows and redraws ONLY the course table, in the same style (columns, MAXIMA rows,
    hatched exam cells of a course without exam, black repêchage cells, watermark); the values are then written as usual.
    Returns the table overlay and the layout of the new rows."""
    from reportlab.lib.utils import ImageReader
    g = layout["grid"]
    W, H = layout["size"]

    def Y(y: float) -> float:
        return H - y

    printed = dict(zip(layout["courses"].get(ref_class, []), [r["label"] for r in layout["rows"]])) | label_fixes(layout)
    rows: list[tuple[str, rs.Line]] = []
    previous = None
    for line in lines:                                     # a MAXIMA row before each group, as on every model
        key = (tuple(line.maxima.get(k, 0) for k in rs.SIMPLE), line.has_exam)
        if key != previous:
            rows.append(("MAXIMA", line))
            previous = key
        rows.append(("COURSE", line))
    top, bottom = g["top"], g["bottom"]
    pitch = min(g["pitch"], (bottom - top) / len(rows))
    if pitch < 7:
        raise BulletinError("Trop de cours pour la page de ce modèle : le bulletin reconstruit n’est pas possible.")
    size = round(min(9.2, pitch * .76), 2)
    buf = BytesIO()
    c = canvas.Canvas(buf, pagesize=(W, H))
    left, right = g["left"], g["right"]
    c.setFillColor(colors.white)
    c.rect(left, Y(bottom), right - left, bottom - top, stroke=0, fill=1)
    rp = g.get("rep")
    if rp:
        c.rect(rp["x0"], Y(bottom), rp["x1"] - rp["x0"], bottom - top, stroke=0, fill=1)
    mark = _watermark(layout)
    if mark is not None and g.get("watermark"):
        wx0, wy0, wx1, wy1 = g["watermark"]
        c.saveState()
        clip = c.beginPath(); clip.rect(left, Y(bottom), right - left, bottom - top); c.clipPath(clip, stroke=0, fill=0)
        c.drawImage(ImageReader(mark), wx0, Y(wy1), wx1 - wx0, wy1 - wy0)
        c.restoreState()
    c.setStrokeColor(colors.black); c.setLineWidth(.75)
    cols = layout["columns"]
    vlines = g["vlines"]
    new_rows = []
    for k, (kind, line) in enumerate(rows):
        y0, y1 = top + k * pitch, top + (k + 1) * pitch
        base = y1 - max(2.0, pitch * .22)
        c.line(left, Y(y1), right, Y(y1))
        c.setFillColor(colors.black)
        if kind == "MAXIMA":
            c.setFont("Times-Bold", size); c.drawString(left + 6, Y(base), "MAXIMA")
            for code, x in cols.items():
                _, maximum = rs.course_cell(line, "SEMESTRIEL", code, {})
                if code.startswith("EX") and not line.has_exam:
                    xl = max((v for v in vlines if v < x), default=x - 15)
                    xr = min((v for v in vlines if v > x), default=x + 15)
                    c.saveState()
                    q = c.beginPath(); q.rect(xl + 3, Y(y1) + 1, xr - xl - 6, pitch - 2); c.clipPath(q, stroke=0, fill=0)
                    c.setLineWidth(.9)
                    xx = xl
                    while xx < xr:
                        c.line(xx, Y(y1), xx, Y(y0)); xx += 2.2
                    c.restoreState(); c.setLineWidth(.75)
                    continue
                if maximum:
                    c.setFont("Times-Bold", size); c.drawCentredString(x, Y(base), str(maximum))
            if rp:
                c.rect(rp["x0"], Y(y1), rp["x1"] - rp["x0"], pitch, stroke=0, fill=1)
        else:
            label = printed.get(line.course_code) or line.label
            c.setFont("Times-Roman", _fit(c, label, "Times-Roman", size, vlines[0] - left - 8))
            c.drawString(left + 6, Y(base), label)
            new_rows.append({"y": round(base, 1), "label": label})
            if rp:
                c.line(rp["x0"], Y(y1), rp["x1"], Y(y1))
                for x in rp.get("inner", []):
                    c.line(x, Y(y1), x, Y(y0))
    for x in vlines:
        c.line(x, Y(bottom), x, Y(top))
    if rp:
        c.line(rp["x0"], Y(bottom), rp["x0"], Y(top))
    c.showPage(); c.save()
    derived = {**layout, "label_fixes": {}, "rows": new_rows, "courses": {ref_class: [line.course_code for kind, line in rows if kind == "COURSE"]},
               "maxima_rows": []}                      # the redrawn table prints the programme's maxima: nothing to cover
    return buf.getvalue(), derived


def _arrange(layout: dict, ref_class: str, lines: list[rs.Line]) -> tuple[list[tuple[str, dict, list[rs.Line]]], list[list[str]]]:
    """The page's own structure with the State's new programme in it (lot 4i): titles and sous-totals stay where the page
    has them; a course keeps its group; a course added by the State joins the group of its neighbour in the programme;
    a removed course leaves; inside a group the programme's order wins. Returns the rows to draw — (kind, skeleton row,
    courses) — and, for every sous-total, the codes it adds up."""
    sk = layout["skeleton"]
    page_codes = layout["courses"].get(ref_class, [])
    segment_of: dict[str, int] = {}
    seg, k = 0, 0
    for row in sk["rows"]:
        if row["kind"] == "COURSE":
            if k < len(page_codes):
                segment_of[page_codes[k]] = seg
            k += 1
        else:
            seg += 1
    order = {line.course_code: i for i, line in enumerate(lines)}
    placed: dict[int, list[rs.Line]] = {}
    for i, line in enumerate(lines):
        s = segment_of.get(line.course_code)
        if s is None:                                       # added by the State: the group of its neighbour
            before = next((segment_of[x.course_code] for x in reversed(lines[:i]) if x.course_code in segment_of), None)
            after = next((segment_of[x.course_code] for x in lines[i + 1:] if x.course_code in segment_of), None)
            s = before if before is not None else after if after is not None else 0
        placed.setdefault(s, []).append(line)
    out: list[tuple[str, dict, list[rs.Line]]] = []
    seg, done = 0, set()
    for row in sk["rows"]:
        if row["kind"] == "COURSE":
            if seg not in done:
                done.add(seg)
                for line in sorted(placed.get(seg, []), key=lambda x: order[x.course_code]):
                    out.append(("COURSE", row, [line]))
        else:
            seg += 1
            out.append((row["kind"], row, []))
    # a sous-total adds up the groups of the courses it added up on the page
    subs = []
    for sub in layout.get("subtotals", []):
        segs = {segment_of[c] for c in sub["courses"] if c in segment_of}
        subs.append([line.course_code for s in sorted(segs) for line in placed.get(s, [])])
    return out, subs


def rebuild_skeleton(layout: dict, ref_class: str, lines: list[rs.Line]) -> tuple[bytes, dict]:
    """Lot 4i — the State added, removed or moved a course on a primary or domain bulletin: the course table is redrawn
    in the page's own style (domain and sub-domain titles with their colour, courses, sous-totals in bold, the printed
    maxima, the column lines, the repêchage cells, the watermark); the rest of the official page stays as it is."""
    from reportlab.lib.utils import ImageReader
    sk = layout["skeleton"]
    W, H = layout["size"]
    primary = layout["family"] == "PRI_TRIM"
    cells, structure = (PRIMARY_MAX, "TRIMESTRIEL") if primary else (DOMAIN_MAX, "SEMESTRIEL")
    printed = dict(zip(layout["courses"].get(ref_class, []), [r["label"] for r in sk["rows"] if r["kind"] == "COURSE"])) | label_fixes(layout)
    rows, subs = _arrange(layout, ref_class, lines)
    top, bottom, left, right = sk["top"], sk["bottom"], sk["left"], sk["right"]
    pitch = min(sk["pitch"], (bottom - top) / max(1, len(rows)))
    if pitch < 7:
        raise BulletinError("Trop de cours pour la page de ce modèle : le bulletin reconstruit n’est pas possible.")

    def Y(y: float) -> float:
        return H - y
    buf = BytesIO()
    c = canvas.Canvas(buf, pagesize=(W, H))
    rp = sk.get("rep")
    x_end = rp["x1"] if rp else right
    c.setFillColor(colors.white)
    c.rect(left, Y(bottom), x_end - left, bottom - top, stroke=0, fill=1)
    mark = _watermark({**layout, "grid": {"watermark": sk.get("watermark")}})
    if mark is not None and sk.get("watermark"):
        wx0, wy0, wx1, wy1 = sk["watermark"]
        c.saveState()
        clip = c.beginPath(); clip.rect(left, Y(bottom), right - left, bottom - top); c.clipPath(clip, stroke=0, fill=0)
        c.drawImage(ImageReader(mark), wx0, Y(wy1), wx1 - wx0, wy1 - wy0)
        c.restoreState()
    if rp:                                                    # the black separator before the repêchage cells
        c.setFillColor(colors.black); c.rect(rp["sep_x0"], Y(bottom), rp["sep_x1"] - rp["sep_x0"], bottom - top, stroke=0, fill=1)
    c.setStrokeColor(colors.black); c.setLineWidth(.75)
    course_size = statistics.median([r["size"] for r in sk["rows"] if r["kind"] == "COURSE"] or [8])
    first_line = sk["bounds"][0] if sk["bounds"] else left + 90
    centre = (left + right) / 2
    new_rows, new_subs, sub_i = [], [], 0
    for k, (kind, row, members) in enumerate(rows):
        y0, y1 = top + k * pitch, top + (k + 1) * pitch
        base = y1 - max(2.0, pitch * .24)
        title = kind not in ("COURSE", "SUBTOTAL")
        if title and tuple(row["bg"]) != (255, 255, 255):
            c.setFillColorRGB(*[v / 255 for v in row["bg"]]); c.rect(left, Y(y1), right - left, pitch, stroke=0, fill=1)
        c.setStrokeColor(colors.black); c.line(left, Y(y1), right, Y(y1))
        if rp:
            if title:
                c.setFillColor(colors.black); c.rect(rp["sep_x1"], Y(y1), rp["x1"] - rp["sep_x1"], pitch, stroke=0, fill=1)
            else:
                c.line(rp["sep_x1"], Y(y1), rp["x1"], Y(y1))
                for x in rp.get("inner", []):
                    c.line(x, Y(y1), x, Y(y0))
                c.line(rp["x1"], Y(y1), rp["x1"], Y(y0))
        c.setFillColor(colors.black)
        size = min(row["size"], pitch * .8)
        if title:
            c.setFont("Times-Bold", size)
            if row["align"] == "center":
                c.drawCentredString(centre, Y(base), row["label"])
            else:
                c.drawString(left + 3, Y(base), row["label"])
            continue
        for x in sk["bounds"]:
            c.line(x, Y(y1), x, Y(y0))
        if kind == "COURSE":
            line = members[0]
            label = printed.get(line.course_code) or line.label
            room = first_line - left - 5
            if c.stringWidth(label, "Times-Roman", 6.5) > room:     # « LECT. – ECRITURE EN … »: on two lines, as on the page
                from reportlab.lib.utils import simpleSplit
                fs = min(6.0, pitch * .44)
                parts = simpleSplit(label, "Times-Roman", fs, room)[:2]
                c.setFont("Times-Roman", fs)
                for n, part in enumerate(parts):
                    c.drawString(left + 3, Y(base - (len(parts) - 1 - n) * fs * .95), part)
            else:
                c.setFont("Times-Roman", _fit(c, label, "Times-Roman", min(course_size, pitch * .8), room))
                c.drawString(left + 3, Y(base), label)
            new_rows.append({"y": round(base, 1), "label": label})
            for cell, col in cells.items():
                maximum = rs.course_cell(line, structure, col, {})[1]
                if maximum:
                    c.setFont("Times-Roman", min(course_size, pitch * .8)); c.drawCentredString(layout["max_columns"][cell], Y(base), str(maximum))
        else:
            codes = subs[sub_i] if sub_i < len(subs) else []
            sub_i += 1
            members_ = [line for line in lines if line.course_code in set(codes)]
            c.setFont("Times-Bold", size); c.drawString(left + 3, Y(base), row["label"])
            for cell, col in cells.items():
                maximum = sum(rs.course_cell(m, structure, col, {})[1] for m in members_)
                if maximum:
                    c.setFont("Times-Bold", min(course_size, pitch * .8)); c.drawCentredString(layout["max_columns"][cell], Y(base), str(maximum))
            new_subs.append({"y": round(base, 1), "courses": codes, "printed": []})
    c.line(left, Y(bottom), left, Y(top)); c.line(right, Y(bottom), right, Y(top))
    c.showPage(); c.save()
    derived = {**layout, "rows": new_rows, "subtotals": new_subs, "maxima_rows": [], "label_fixes": {},
               "courses": {ref_class: [members[0].course_code for kind, _, members in rows if kind == "COURSE"]}}
    return buf.getvalue(), derived


def bulletins_pdf(ref_class: str, lines: list[rs.Line], school: SchoolHeader, pupils: list[PupilBulletin], year_label: str = "",
                  official: dict[str, tuple[list[int], bool]] | None = None) -> bytes:
    """One official page per pupil, filled; the pages share the official page's images (one copy in the file). When the
    class follows a new model of the State (official = the maxima printed on the page, by course), the table is rebuilt."""
    layout = layout_for(ref_class)
    if layout is None:
        raise BulletinError("Le bulletin officiel de cette classe n’est pas encore disponible.")
    if layout["family"] not in FAMILIES:
        raise BulletinError("Ce modèle de bulletin officiel arrive bientôt.")
    table = None
    how = plan(layout, ref_class, lines, official)
    if how == "IMPOSSIBLE":
        raise BulletinError("Le nouveau modèle de l’État pour cette classe ne peut pas encore être imprimé : "
                            "la grille de sa page officielle n’est pas mesurée.")
    if how == "REBUILD":
        table, layout = (rebuild_table if layout["family"] == "SEM_MAXIMA" else rebuild_skeleton)(layout, ref_class, lines)
    source = _reader(layout["file"]).pages[layout["page"] - 1]
    writer = PdfWriter()
    for pupil in pupils:
        # a NEW page per pupil (adding the same source page twice would return one shared page: values piled up)
        page = writer.add_blank_page(width=float(source.mediabox.width), height=float(source.mediabox.height))
        page.merge_page(source)
        if table is not None:
            page.merge_page(PdfReader(BytesIO(table)).pages[0])
        page.merge_page(PdfReader(BytesIO(_overlay(layout, ref_class, lines, school, pupil, year_label))).pages[0])
    writer.add_metadata({"/Title": f"Bulletins {ref_class} — modèle officiel", "/Producer": "EduSync"})
    writer.compress_identical_objects(remove_duplicates=True, remove_unreferenced=True)
    out = BytesIO(); writer.write(out)
    return out.getvalue()
