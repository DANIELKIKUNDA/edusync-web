"""This year beside last year on paper: the same as on the screen, nothing is computed here. A4 upright."""
from __future__ import annotations

import io
from typing import Any
from xml.sax.saxutils import escape

from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, TableStyle

from edusync.adapters.documents.letterhead import INK, MUTED, FitTable, footer_canvas, full_widths, letterhead
from edusync.adapters.documents.organisation_figures import LINE, SIDE, SOFT, _n


def evolution_pdf(d: dict[str, Any]) -> bytes:
    """`d` is what the screen received: the whole organisation, or one of its schools."""
    school, width, owner = d.get("school"), A4[0] - 2 * SIDE, {"name": d["organisation"]}
    title = f"D’une année à l’autre — {school['name']}" if school else "D’une année à l’autre"
    base = getSampleStyleSheet()["Normal"]
    head = ParagraphStyle("oe-h", parent=base, fontName="Helvetica-Bold", fontSize=10.5, leading=14, textColor=INK, spaceBefore=4 * mm, spaceAfter=1.5 * mm, keepWithNext=1)
    note = ParagraphStyle("oe-n", parent=base, fontSize=8.5, leading=12, textColor=MUTED, spaceBefore=1.5 * mm)
    story = letterhead(owner, width, title, " ; ".join(f"{y['last']} et {y['now']}" for y in d["years"]), compact=True)
    if not d["years"]:
        story.append(Paragraph("Aucune école n’a encore deux années dans EduSync.", note))
    else:
        for name, first, lines in (*([] if school else [("Par école", "École", d["by_school"])]), ("Par section", "Section", d["by_section"]), ("Par niveau", "Niveau", d["by_level"])):
            story += [Paragraph(name, head), _table(first, lines, d, width)]
        if d["movements"]:
            story.append(Paragraph("Abandons : ceux de l’année passée sont comptés jusqu’au même jour de l’année scolaire. Pas revenus : élèves présents jusqu’à la fin de l’année passée, qui avaient "
                                   "une classe suivante dans l’école et qui n’y sont pas inscrits cette année. Nouveaux : élèves qui n’y étaient pas inscrits l’année passée.", note))
    if not school:
        story += [Paragraph(f"Non comparé — {escape(m['name'])} : {m['why'][0].lower()}{m['why'][1:]}.", note) for m in d["missing"]]
    out = io.BytesIO()
    SimpleDocTemplate(out, pagesize=A4, leftMargin=SIDE, rightMargin=SIDE, topMargin=9 * mm, bottomMargin=15 * mm, title=title, author=d["organisation"]).build(story, canvasmaker=footer_canvas(owner, title))
    return out.getvalue()


def _signed(value: float) -> str:
    return f"+{_n(value)}" if value > 0 else _n(value)


def _table(first: str, lines: list[dict[str, Any]], d: dict[str, Any], width: float) -> FitTable:
    moves = d["movements"]

    def row(x: dict[str, Any], label: str) -> list[str]:
        cells = [label, _n(x["pupils_last"]), _n(x["pupils"]), _signed(x["difference"]), "—" if x["growth"] is None else f"{_signed(x['growth'])} %"]
        return cells + ([_n(x["dropouts_same_day"]), _n(x["dropouts"]), _n(x["not_back"]), _n(x["new"])] if moves else [])
    rows = [["", "Élèves inscrits", "", "", "", *(["Abandons", "", "Pas revenus", "Nouveaux"] if moves else [])],
            [first, "Avant", "Cette année", "Écart", "%", *(["Avant", "Cette année", "", ""] if moves else [])], *(row(x, x["label"]) for x in lines), row(d["total"], "Total")]
    table = FitTable(rows, colWidths=full_widths([42, 14, 19, 14, 17, *([14, 19, 19, 17] if moves else [])], width), repeatRows=2)
    spans = [("SPAN", (1, 0), (4, 0)), *([("SPAN", (5, 0), (6, 0)), ("SPAN", (7, 0), (7, 1)), ("SPAN", (8, 0), (8, 1))] if moves else [])]
    table.setStyle(TableStyle([
        *spans, ("FONTNAME", (0, 0), (-1, 1), "Helvetica-Bold"), ("FONTNAME", (0, -1), (-1, -1), "Helvetica-Bold"), ("FONTSIZE", (0, 0), (-1, -1), 8.5), ("TEXTCOLOR", (0, 0), (-1, -1), INK),
        ("BACKGROUND", (0, 0), (-1, 1), SOFT), ("BACKGROUND", (0, -1), (-1, -1), SOFT), ("GRID", (0, 0), (-1, -1), .4, LINE), ("ALIGN", (1, 0), (-1, -1), "RIGHT"), ("ALIGN", (1, 0), (-1, 0), "CENTER"),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("TOPPADDING", (0, 0), (-1, -1), 2.5), ("BOTTOMPADDING", (0, 0), (-1, -1), 3.5)]))
    return table
