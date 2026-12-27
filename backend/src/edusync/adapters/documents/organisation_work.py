"""What each school still has to finish, on paper: the same as on the screen, nothing is computed here. A4 upright."""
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

GRID = [("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"), ("FONTSIZE", (0, 0), (-1, -1), 8.5), ("TEXTCOLOR", (0, 0), (-1, -1), INK), ("BACKGROUND", (0, 0), (-1, 0), SOFT), ("GRID", (0, 0), (-1, -1), .4, LINE),
        ("ALIGN", (1, 0), (-1, -1), "RIGHT"), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("TOPPADDING", (0, 0), (-1, -1), 2.5), ("BOTTOMPADDING", (0, 0), (-1, -1), 3.5)]


def day(iso: str | None) -> str:
    return "/".join(reversed(iso.split("-"))) if iso else "jamais"


def table(rows: list[list[str]], widths: list[int], width: float) -> FitTable:
    found = FitTable(rows, colWidths=full_widths(widths, width), repeatRows=1)
    found.setStyle(TableStyle(GRID))
    return found


def styles() -> tuple[ParagraphStyle, ParagraphStyle]:
    base = getSampleStyleSheet()["Normal"]
    return (ParagraphStyle("ow-h", parent=base, fontName="Helvetica-Bold", fontSize=10.5, leading=14, textColor=INK, spaceBefore=4 * mm, spaceAfter=1.5 * mm, keepWithNext=1),
            ParagraphStyle("ow-n", parent=base, fontSize=8.5, leading=12, textColor=MUTED, spaceBefore=1.5 * mm))


def printed(story: list, owner: dict[str, str], title: str) -> bytes:
    out = io.BytesIO()
    SimpleDocTemplate(out, pagesize=A4, leftMargin=SIDE, rightMargin=SIDE, topMargin=9 * mm, bottomMargin=15 * mm, title=title, author=owner["name"]).build(story, canvasmaker=footer_canvas(owner, title))
    return out.getvalue()


def work_pdf(d: dict[str, Any]) -> bytes:
    width, owner, title = A4[0] - 2 * SIDE, {"name": d["organisation"]}, "Suivi des écoles"
    head, note = styles()
    story = letterhead(owner, width, title, f"Au {day(d['on'])}", compact=True)
    if d["danger"]:
        held = [x for x in d["by_school"] if x["danger"]]
        story += [Paragraph("Élèves en danger", head), table([["École", "Élèves", "Absences et échec", "Absences seulement", "Échec seulement"],
                                                                *([x["name"], *(_n(x["danger"][k]) for k in ("pupils", "both", "absent", "failing"))] for x in held),
                                                                ["Total", *(_n(d["danger"][k]) for k in ("pupils", "both", "absent", "failing"))]], [50, 16, 28, 30, 26], width),
                  Paragraph("En danger : beaucoup d’absences et un échec à la dernière proclamation. Les jours renvoyés pour les frais ne sont pas comptés.", note)]
    for x in d["by_school"]:
        story += [Paragraph(f"{escape(x['name'])} — dernière utilisation : {day(x['last_use'])}", head)]
        story += [table([["Travail", "Fait", "Reste", "%"], *([t["label"], f"{_n(t['done'])} sur {_n(t['total'])}", _n(t["left"]), f"{t['share']} %"] for t in x["tasks"])], [90, 30, 20, 16], width)] if x["tasks"] else []
    story += [Paragraph(f"Non compté — {escape(m['name'])} : {m['why'][0].lower()}{m['why'][1:]}.", note) for m in d["missing"]]
    return printed(story, owner, title)
