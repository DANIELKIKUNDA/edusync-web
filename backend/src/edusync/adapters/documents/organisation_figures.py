"""The figures of an organisation on paper: the same as on the screen, nothing is computed here. A4 upright."""
from __future__ import annotations

import io
from typing import Any

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, TableStyle

from edusync.adapters.documents.letterhead import INK, MUTED, FitTable, footer_canvas, full_widths, letterhead

SIDE = 12 * mm
LINE, SOFT = colors.HexColor("#98a2b3"), colors.HexColor("#eef2f7")


def _n(value: float) -> str:
    return f"{value:,}".replace(",", " ").replace(".", ",")


def figures_pdf(d: dict[str, Any]) -> bytes:
    """`d` is what the screen received: the whole organisation, or one of its schools."""
    school, width = d.get("school"), A4[0] - 2 * SIDE
    title = f"Effectifs — {school['name']}" if school else "Effectifs de l’organisation"
    owner = {"name": d["organisation"]}
    base = getSampleStyleSheet()["Normal"]
    head = ParagraphStyle("of-h", parent=base, fontName="Helvetica-Bold", fontSize=10.5, leading=14, textColor=INK, spaceBefore=4 * mm, spaceAfter=1.5 * mm, keepWithNext=1)
    note = ParagraphStyle("of-n", parent=base, fontSize=8.5, leading=12, textColor=MUTED)
    years = ", ".join(d["years"])
    story = letterhead(owner, width, title, f"Année scolaire : {years}" if years else "", compact=True)
    if school and d["missing"]:
        story.append(Paragraph(d["missing"], note))
    if not school:
        story += [Paragraph("Par école", head), _table("École", d["by_school"], d, width)]
    for name, first, lines in (("Par section", "Section", d["by_section"]), ("Par niveau", "Niveau", d["by_level"]), ("Par option", "Option", d["by_option"])):
        if lines:
            story += [Paragraph(name, head), _table(first, lines, d, width)]
    if school and d["classes"]:
        story += [Paragraph("Par classe", head), _table("Classe", d["classes"], d, width, rooms=True)]
    story.append(Spacer(1, 3 * mm))
    if d["movements"]:
        story.append(Paragraph("Élèves : ceux qui sont encore à l’école. Taux : abandons sur 100 élèves inscrits cette année.", note))
    if not school:
        story += [Paragraph(f"Non compté — {m['name']} : {m['why'].lower()}.", ParagraphStyle("of-m", parent=note)) for m in d["missing"]]
    out = io.BytesIO()
    SimpleDocTemplate(out, pagesize=A4, leftMargin=SIDE, rightMargin=SIDE, topMargin=9 * mm, bottomMargin=15 * mm, title=title, author=d["organisation"]).build(
        story, canvasmaker=footer_canvas(owner, title))
    return out.getvalue()


def _table(first: str, lines: list[dict[str, Any]], d: dict[str, Any], width: float, *, rooms: bool = False) -> FitTable:
    """`rooms`: each line is one class, so no number of classes and no rate. The deaths have their column only when there is one."""
    deaths = d["movements"] and bool(d["total"]["deaths"])
    def row(x: dict[str, Any], label: str) -> list[str]:
        p = x["pupils"]
        cells = [label, *([] if rooms else [_n(x["classes"])]), _n(p["girls"]), _n(p["boys"]), _n(p["total"])]
        return cells + ([_n(x["dropouts"]["total"]), _n(x["transfers"]["total"]), *([_n(x["deaths"])] if deaths else []), *([] if rooms else [f"{_n(x['dropout_rate'])} %"])] if d["movements"] else [])
    rows = [[first, *([] if rooms else ["Classes"]), "Filles", "Garçons", "Élèves", *(["Abandons", "Transferts", *(["Décès"] if deaths else []), *([] if rooms else ["Taux"])] if d["movements"] else [])],
            *(row(x, x["label"]) for x in lines), row(d["total"], "Total")]
    table = FitTable(rows, colWidths=full_widths([46, *[15] * (len(rows[0]) - 1)], width), repeatRows=1)
    table.setStyle(TableStyle([
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"), ("FONTNAME", (0, -1), (-1, -1), "Helvetica-Bold"), ("FONTSIZE", (0, 0), (-1, -1), 8.5), ("TEXTCOLOR", (0, 0), (-1, -1), INK),
        ("BACKGROUND", (0, 0), (-1, 0), SOFT), ("BACKGROUND", (0, -1), (-1, -1), SOFT), ("GRID", (0, 0), (-1, -1), .4, LINE), ("ALIGN", (1, 0), (-1, -1), "RIGHT"),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("TOPPADDING", (0, 0), (-1, -1), 2.5), ("BOTTOMPADDING", (0, 0), (-1, -1), 3.5)]))
    return table
