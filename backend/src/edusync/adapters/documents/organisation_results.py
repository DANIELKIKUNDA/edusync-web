"""The results of an organisation on paper: the same as on the screen, nothing is computed here. A4 upright, one section."""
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

_STYLE = [("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"), ("FONTSIZE", (0, 0), (-1, -1), 8.5), ("TEXTCOLOR", (0, 0), (-1, -1), INK), ("BACKGROUND", (0, 0), (-1, 0), SOFT),
          ("GRID", (0, 0), (-1, -1), .4, LINE), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("TOPPADDING", (0, 0), (-1, -1), 2.5), ("BOTTOMPADDING", (0, 0), (-1, -1), 3.5)]


def _place(x: dict[str, Any]) -> str:
    return f"{x['place']}e" if x["place"] > 1 else "1re" if x["sex"] == "F" else "1er"


def results_pdf(d: dict[str, Any]) -> bytes:
    """`d` is what the screen received: the whole organisation, or one of its schools."""
    school, width, owner = d.get("school"), A4[0] - 2 * SIDE, {"name": d["organisation"]}
    title = f"Résultats — {school['name']}" if school else "Résultats des écoles"
    section = next((s for s in d["sections"] if s["code"] == d["section"]), None)
    column = next((c["label"] for c in section["columns"] if c["code"] == d["column"]), "") if section else ""
    base = getSampleStyleSheet()["Normal"]
    head = ParagraphStyle("or-h", parent=base, fontName="Helvetica-Bold", fontSize=10.5, leading=14, textColor=INK, spaceBefore=4 * mm, spaceAfter=1.5 * mm, keepWithNext=1)
    note = ParagraphStyle("or-n", parent=base, fontSize=8.5, leading=12, textColor=MUTED, spaceBefore=1.5 * mm)
    story = letterhead(owner, width, title, f"Section : {section['label']} · {column}" if column else "", compact=True)
    if not d["total"]["taking_part"]:
        story.append(Paragraph("Aucun résultat proclamé pour le moment.", note))
    else:
        rooms = [("Par classe", "Classe", d["classes"], True)] if school else [("Par école", "École", d["by_school"], False)]
        for name, first, lines, single in (*rooms, ("Par niveau", "Niveau", d["by_level"], False), ("Par option", "Option", d["by_option"], False)):
            if lines:
                story += [Paragraph(name, head), _table(first, lines, d["total"], width, single)]
        story.append(Paragraph("Réussite : élèves qui ont réussi, repêchage compris, sur 100 élèves qui ont participé. Seuls les résultats proclamés sont comptés.", note))
        for name, best in (("Les meilleurs élèves", d.get("best", [])), *((f"Les meilleurs — {g['label']}", g["best"]) for g in d.get("best_by_option", []))):
            if best:
                story += [Paragraph(escape(name), head), _best(best, width, bool(school))]
    if not school:
        story += [Paragraph(f"Non compté — {escape(m['name'])} : {m['why'][0].lower()}{m['why'][1:]}.", note) for m in d["missing"]]
    out = io.BytesIO()
    SimpleDocTemplate(out, pagesize=A4, leftMargin=SIDE, rightMargin=SIDE, topMargin=9 * mm, bottomMargin=15 * mm, title=title, author=d["organisation"]).build(story, canvasmaker=footer_canvas(owner, title))
    return out.getvalue()


def _table(first: str, lines: list[dict[str, Any]], total: dict[str, Any], width: float, single: bool) -> FitTable:
    def row(x: dict[str, Any], label: str) -> list[str]:
        rate = "Pas encore proclamé" if x["rate"] is None else f"{_n(x['rate'])} %"
        return [label, *([] if single else [_n(x["classes"])]), _n(x["taking_part"]), _n(x["passed"]), _n(x["taking_part"] - x["passed"]), rate]
    rows = [[first, *([] if single else ["Classes"]), "Participants", "Ont réussi", "N’ont pas réussi", "Réussite"], *(row(x, x["label"]) for x in lines), row(total, "Total")]
    table = FitTable(rows, colWidths=full_widths([46, *([] if single else [14]), 19, 19, 24, 26], width), repeatRows=1)
    table.setStyle(TableStyle([*_STYLE, ("FONTNAME", (0, -1), (-1, -1), "Helvetica-Bold"), ("BACKGROUND", (0, -1), (-1, -1), SOFT), ("ALIGN", (1, 0), (-1, -1), "RIGHT")]))
    return table


def _best(best: list[dict[str, Any]], width: float, single: bool) -> FitTable:
    rows = [["Place", "Nom, post-nom et prénom", *([] if single else ["École"]), "Classe", "%", "Mention"],
            *([_place(x), x["name"], *([] if single else [x["school"]]), x["class"], x["percent"], x["mention"]] for x in best)]
    table = FitTable(rows, colWidths=full_widths([12, 52, *([] if single else [44]), 26, 13, 22], width), repeatRows=1)
    table.setStyle(TableStyle([*_STYLE, ("ALIGN", (-2, 0), (-2, -1), "RIGHT")]))
    return table
