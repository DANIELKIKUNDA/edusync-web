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
    conduct: dict[str, str] = field(default_factory=dict)
    printable_columns: tuple[str, ...] = SEMESTER_COLUMNS     # the columns already reached in the year


@dataclass
class SchoolHeader:
    name: str = ""
    city: str = ""
    commune: str = ""
    educational_province: str = ""
    code: str = ""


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
        put(f["ne_le"]["x"] + 1, f["ne_le"]["y"] - .4, pupil.birth_date, 8.5, align="left")
    for key, value in (("id", pupil.national_id), ("perm", pupil.permanent_number), ("code", school.code)):
        box = layout["boxes"].get(key)
        if box and box.get("y") and value:
            for x, ch in zip(box["centers"], value.replace(" ", "")):
                put(x, box["y"], ch, 9)

    cols = layout["columns"]
    order = layout["courses"][ref_class]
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

    s = layout["summary"]
    for col in SEMESTER_COLUMNS:
        x = cols[col]
        _, general_max, _ = rs.pupil_column(lines, "SEMESTRIEL", col, {})
        # owner 2026-11-26: « le maximum général, on l'écrit toujours en rouge »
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
                put(slash + 1.8, s["PLACE"] - .3, str(pupil.participants), 8, align="left")
            else:
                put(x, s["PLACE"] - .3, f"{r.place}/{pupil.participants}", 8)
        elif r.status == "NON_CLASSE":
            put(x, s["PLACE"] - .3, "N.C.", 7.5, RED)
        if col in ("P1", "P2", "P3", "P4"):
            put(x, s["APPLICATION"] - .3, rs.application(r, col), 8.5)
            put(x, s["CONDUITE"] - .3, pupil.conduct.get(col, ""), 8.5)
    c.showPage(); c.save()
    return buf.getvalue()


def bulletins_pdf(ref_class: str, lines: list[rs.Line], school: SchoolHeader, pupils: list[PupilBulletin], year_label: str = "") -> bytes:
    """One official page per pupil, filled; the pages share the official page's images (one copy in the file)."""
    layout = layout_for(ref_class)
    if layout is None:
        raise BulletinError("Le bulletin officiel de cette classe n’est pas encore disponible.")
    if layout["family"] != "SEM_MAXIMA":
        raise BulletinError("Ce modèle de bulletin officiel arrive bientôt.")
    source = _reader(layout["file"]).pages[layout["page"] - 1]
    writer = PdfWriter()
    for pupil in pupils:
        # a NEW page per pupil (adding the same source page twice would return one shared page: values piled up)
        page = writer.add_blank_page(width=float(source.mediabox.width), height=float(source.mediabox.height))
        page.merge_page(source)
        page.merge_page(PdfReader(BytesIO(_overlay(layout, ref_class, lines, school, pupil, year_label))).pages[0])
    writer.add_metadata({"/Title": f"Bulletins {ref_class} — modèle officiel MINEDUC 2024-2025", "/Producer": "EduSync"})
    writer.compress_identical_objects(remove_duplicates=True, remove_unreferenced=True)
    out = BytesIO(); writer.write(out)
    return out.getvalue()
