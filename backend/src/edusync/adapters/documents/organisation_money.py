"""The money of an organisation on paper: the same as on the screen, one table for each currency. A4 upright."""
from __future__ import annotations

import io
from decimal import Decimal
from typing import Any

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, TableStyle

from edusync.adapters.documents.letterhead import INK, MUTED, FitTable, footer_canvas, full_widths, letterhead

SIDE = 12 * mm
LINE, SOFT = colors.HexColor("#98a2b3"), colors.HexColor("#eef2f7")
CURRENCY = {"CDF": "Francs congolais (FC)", "USD": "Dollars ($)"}
_CAME = (("today", "Aujourd’hui"), ("week", "Cette semaine"), ("month", "Ce mois"), ("year", "Depuis la rentrée"))


def _m(value: str) -> str:
    amount = Decimal(value)
    return (f"{amount:,.0f}" if amount == amount.to_integral() else f"{amount:,.2f}").replace(",", " ").replace(".", ",")


def money_pdf(d: dict[str, Any]) -> bytes:
    """`d` is what the screen received: the whole organisation, or one of its schools."""
    school, width = d.get("school"), A4[0] - 2 * SIDE
    title = f"Argent — {school['name']}" if school else "Argent de l’organisation"
    owner, years = {"name": d["organisation"]}, ", ".join(d["years"])
    base = getSampleStyleSheet()["Normal"]
    head = ParagraphStyle("om-h", parent=base, fontName="Helvetica-Bold", fontSize=10.5, leading=14, textColor=INK, spaceBefore=4 * mm, spaceAfter=1.5 * mm, keepWithNext=1)
    note = ParagraphStyle("om-n", parent=base, fontSize=8.5, leading=12, textColor=MUTED)
    story = letterhead(owner, width, title, f"Année scolaire : {years}" if years else "", compact=True)
    if school and d["missing"]:
        story.append(Paragraph(d["missing"], note))
    for code, words in CURRENCY.items():
        came = next((r for r in d["total"]["received"] if r["currency"] == code), None)
        asked = next((f for f in d["total"]["fees"] if f["currency"] == code), None)
        if came:
            story += [Paragraph(f"{words} : argent reçu", head), _grid([[label for _k, label in _CAME], [_m(came[k]) for k, _l in _CAME]], [1] * 4, width, total=False, first="RIGHT")]
        if asked:
            for name, first, lines in ((("Par classe", "Classe", d["classes"]) if school else ("Par école", "École", d["by_school"])), ("Par section", "Section", d["by_section"])):
                story += [Paragraph(f"{words} : frais, {name.lower()}", head), _table(first, lines, d["total"], code, width)]
    story += [Spacer(1, 3 * mm), Paragraph("À payer : les frais dont la date est passée. Un mois scolaire compte une fois terminé. Payé : la part de ces frais déjà payée.", note)]
    if not school:
        story += [Paragraph(f"Non compté — {m['name']} : {m['why'].lower()}.", note) for m in d["missing"]]
    out = io.BytesIO()
    SimpleDocTemplate(out, pagesize=A4, leftMargin=SIDE, rightMargin=SIDE, topMargin=9 * mm, bottomMargin=15 * mm, title=title, author=d["organisation"]).build(
        story, canvasmaker=footer_canvas(owner, title))
    return out.getvalue()


def _table(first: str, lines: list[dict[str, Any]], total: dict[str, Any], code: str, width: float) -> FitTable:
    def row(x: dict[str, Any], label: str) -> list[str] | None:
        f = next((f for f in x["fees"] if f["currency"] == code), None)
        return f and [label, _m(f["due"]), _m(f["due_settled"]), _m(f["late"]), "—" if f["rate"] is None else f"{str(f['rate']).replace('.', ',')} %", _m(f["left"])]
    rows = [r for r in (row(x, x["label"]) for x in lines) if r]
    return _grid([[first, "À payer", "Payé", "En retard", "Taux", "Reste de l’année"], *rows, row(total, "Total")], [44, 22, 22, 22, 13, 24], width)


def _grid(rows: list[list[str]], widths: list[int], width: float, *, total: bool = True, first: str = "LEFT") -> FitTable:
    table = FitTable(rows, colWidths=full_widths(widths, width), repeatRows=1)
    bold = [("FONTNAME", (0, -1), (-1, -1), "Helvetica-Bold"), ("BACKGROUND", (0, -1), (-1, -1), SOFT)] if total else []
    table.setStyle(TableStyle([
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"), ("FONTSIZE", (0, 0), (-1, -1), 8.5), ("TEXTCOLOR", (0, 0), (-1, -1), INK), ("BACKGROUND", (0, 0), (-1, 0), SOFT),
        ("GRID", (0, 0), (-1, -1), .4, LINE), ("ALIGN", (0, 0), (-1, -1), "RIGHT"), ("ALIGN", (0, 0), (0, -1), first), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 2.5), ("BOTTOMPADDING", (0, 0), (-1, -1), 3.5), *bold]))
    return table
