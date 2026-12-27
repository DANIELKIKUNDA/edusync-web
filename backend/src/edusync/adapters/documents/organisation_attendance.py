"""The calls of an organisation on paper: the same as on the screen, nothing is computed here. A4 upright, one month."""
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

MONTHS = ("janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre", "novembre", "décembre")


def attendance_pdf(d: dict[str, Any]) -> bytes:
    """`d` is what the screen received: the whole organisation, or one of its schools."""
    school, width, owner = d.get("school"), A4[0] - 2 * SIDE, {"name": d["organisation"]}
    title = f"Présences — {school['name']}" if school else "Présences des élèves"
    base = getSampleStyleSheet()["Normal"]
    head = ParagraphStyle("oa-h", parent=base, fontName="Helvetica-Bold", fontSize=10.5, leading=14, textColor=INK, spaceBefore=4 * mm, spaceAfter=1.5 * mm, keepWithNext=1)
    note = ParagraphStyle("oa-n", parent=base, fontSize=8.5, leading=12, textColor=MUTED, spaceBefore=1.5 * mm)
    until = "/".join(reversed(d["until"].split("-")))
    story = letterhead(owner, width, title, f"Mois de {MONTHS[int(d['month'][5:]) - 1]} {d['month'][:4]}, jusqu’au {until}", compact=True)
    if not d["total"]["calls"]:
        story.append(Paragraph("Aucun appel fait dans EduSync ce mois.", note))
    else:
        for name, first, lines in (("Par classe", "Classe", d["classes"]) if school else ("Par école", "École", d["by_school"]), ("Par section", "Section", d["by_section"]), ("Par niveau", "Niveau", d["by_level"])):
            story += [Paragraph(name, head), _table(first, lines, d["total"], width)]
        story.append(Paragraph("Absences et retards : sur 100 élèves appelés. Seuls les jours de classe et les appels faits sont comptés. Sans motif : jours d’absence que l’école n’a pas encore justifiés.", note))
    if not school:
        story += [Paragraph(f"Non compté — {escape(m['name'])} : {m['why'][0].lower()}{m['why'][1:]}.", note) for m in d["missing"]]
    out = io.BytesIO()
    SimpleDocTemplate(out, pagesize=A4, leftMargin=SIDE, rightMargin=SIDE, topMargin=9 * mm, bottomMargin=15 * mm, title=title, author=d["organisation"]).build(story, canvasmaker=footer_canvas(owner, title))
    return out.getvalue()


def _table(first: str, lines: list[dict[str, Any]], total: dict[str, Any], width: float) -> FitTable:
    def share(value: float | None) -> str:
        return "—" if value is None else f"{_n(value)} %"

    def row(x: dict[str, Any], label: str) -> list[str]:
        return [label, f"{_n(x['calls'])} sur {_n(x['expected'])}", _n(x["absent"]), share(x["absence_rate"]), _n(x["unjustified"]), _n(x["late"]), share(x["late_rate"])]
    rows = [[first, "Appels faits", "Absences", "Taux", "Sans motif", "Retards", "Taux"], *(row(x, x["label"]) for x in lines), row(total, "Total")]
    table = FitTable(rows, colWidths=full_widths([46, 26, 18, 16, 20, 17, 16], width), repeatRows=1)
    table.setStyle(TableStyle([
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"), ("FONTNAME", (0, -1), (-1, -1), "Helvetica-Bold"), ("FONTSIZE", (0, 0), (-1, -1), 8.5), ("TEXTCOLOR", (0, 0), (-1, -1), INK),
        ("BACKGROUND", (0, 0), (-1, 0), SOFT), ("BACKGROUND", (0, -1), (-1, -1), SOFT), ("GRID", (0, 0), (-1, -1), .4, LINE), ("ALIGN", (1, 0), (-1, -1), "RIGHT"),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("TOPPADDING", (0, 0), (-1, -1), 2.5), ("BOTTOMPADDING", (0, 0), (-1, -1), 3.5)]))
    return table
