"""The register of a month on paper (owner, 2026-12-24: « le registre est le premier document administratif »).

The same figures as the screen: nothing is computed here. A4 landscape, the names repeated by page, room to sign."""
from __future__ import annotations

import io
from datetime import date
from typing import Any

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from edusync.modules.attendance.domain.family_letter import MONTHS
from edusync.modules.documents.application.letterhead import INK, MUTED, fit_text, footer_canvas, letterhead

SHOWN = {"ABSENT": "A", "JUSTIFIED": "J", "LATE": "R", "PRESENT": "·"}
LINE, SOFT = colors.HexColor("#98a2b3"), colors.HexColor("#eef2f7")
WEEKDAY = "LMMJVSD"
SIDE, NUMBER, TOTAL = 10 * mm, 7 * mm, 10 * mm


def _n(value: int | None) -> str:
    return "—" if value is None else f"{value:,}".replace(",", " ")


def _short(iso: str) -> str:
    return f"{iso[8:]}/{iso[5:7]}"


def month_label(month: str) -> str:
    return f"{MONTHS[int(month[5:]) - 1]} {month[:4]}"


def register_pdf(school: dict[str, Any], r: dict[str, Any]) -> bytes:
    width = landscape(A4)[0] - 2 * SIDE
    title = f"Registre d’appel — {r['class']['label']} — {month_label(r['month'])}"
    base = getSampleStyleSheet()["Normal"]
    small = ParagraphStyle("rg", parent=base, fontSize=8.5, leading=12, textColor=MUTED)
    out = io.BytesIO()
    doc = SimpleDocTemplate(out, pagesize=landscape(A4), leftMargin=SIDE, rightMargin=SIDE, topMargin=9 * mm, bottomMargin=15 * mm, title=title, author=str(school.get("name") or "École"))
    story = letterhead(school, width, title, f"Titulaire : {r['class']['titular']}" if r["class"]["titular"] else "", compact=True)
    if r["columns"]:
        story += [_table(r, width), Spacer(1, 2 * mm), Paragraph("A : absent · J : absence justifiée · R : en retard · point : présent. Un élève en retard compte comme présent.", small)]
    else:
        story.append(Paragraph("Aucun appel ce mois.", small))
    story.append(KeepTogether([Spacer(1, 3 * mm), *_figures(r, small), Spacer(1, 7 * mm), _signatures(width)]))
    doc.build(story, canvasmaker=footer_canvas(school, title))
    return out.getvalue()


def _table(r: dict[str, Any], width: float) -> Table:
    columns = r["columns"]
    n = len(columns)
    day = min(8 * mm, (width - NUMBER - 48 * mm - 3 * TOTAL) / n)
    name = min(75 * mm, width - NUMBER - 3 * TOTAL - n * day)
    size = 8 if day > 5 * mm else 6
    dates = [date.fromisoformat(c["day"]) for c in columns]
    twice = any(c["moment"] == "EXIT" for c in columns)
    head = ["N°", "Élève", *(f"{WEEKDAY[d.weekday()]}\n{d.day}" + (("\nS" if c["moment"] == "EXIT" else "\nE") if twice else "") for d, c in zip(dates, columns)), "Abs.", "Ret.", "Prés."]
    rows, style = [head], [
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"), ("FONTSIZE", (0, 0), (-1, -1), 8), ("FONTSIZE", (2, 0), (1 + n, -1), size), ("LEADING", (0, 0), (-1, -1), 9),
        ("TEXTCOLOR", (0, 0), (-1, -1), INK), ("GRID", (0, 0), (-1, -1), .4, LINE), ("BACKGROUND", (0, 0), (-1, 0), SOFT), ("ALIGN", (2, 0), (-1, -1), "CENTER"),
        ("ALIGN", (0, 0), (0, -1), "RIGHT"), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("TOPPADDING", (0, 0), (-1, -1), 1.2), ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
        ("LEFTPADDING", (0, 0), (0, -1), 1), ("RIGHTPADDING", (0, 0), (0, -1), 3), ("LEFTPADDING", (2, 0), (-1, -1), 0), ("RIGHTPADDING", (2, 0), (-1, -1), 0)]
    for i, p in enumerate(r["pupils"], 1):
        marks = [SHOWN.get(m or "", "") for m in p["marks"]]
        note = f" ({'autre classe jusqu’au' if p['from_class'] else 'arrivée'} {_short(p['arrived'])})" if p["arrived"] else ""
        label = fit_text(p["name"], "Helvetica", 8, name - 13 - 4.2 * len(note)) + note
        if p["left"]:
            stop = sum(1 for c in columns if c["day"] < p["left"]["day"])
            said = f"{p['left']['why']} le {_short(p['left']['day'])}"
            totals: list[str] = ["", "", ""]
            if (n - stop) * day + 3 * TOTAL > 32 * mm:
                marks[stop:], totals[0] = [""] * (n - stop), ""
                line = [str(i), label, *marks, *totals]
                line[2 + stop] = said
            else:                                                    # left at the end of the month: the totals alone have the room
                line = [str(i), label, *marks, said, "", ""]
                stop = n
            style += [("SPAN", (2 + stop, i), (-1, i)), ("ALIGN", (2 + stop, i), (-1, i), "LEFT"), ("LEFTPADDING", (2 + stop, i), (2 + stop, i), 3), ("FONTSIZE", (2 + stop, i), (2 + stop, i), 7.5),
                      ("TEXTCOLOR", (2 + stop, i), (-1, i), MUTED)]
        else:
            line = [str(i), label, *marks, str(p["absent"]), str(p["late"]), str(p["present"])]
        for k, m in enumerate(p["marks"]):
            if m in ("ABSENT", "JUSTIFIED", "LATE") and line[2 + k] in ("A", "J", "R"):
                style += [("FONTNAME", (2 + k, i), (2 + k, i), "Helvetica-Bold"), ("BACKGROUND", (2 + k, i), (2 + k, i), SOFT)]
        rows.append(line)
    f = r["figures"]
    rows.append(["", "Total", *[""] * n, _n(f["absent"]), _n(f["late"]), _n(f["present"])])
    style += [("FONTNAME", (0, -1), (-1, -1), "Helvetica-Bold"), ("SPAN", (2, -1), (1 + n, -1))]
    return Table(rows, colWidths=[NUMBER, name, *[day] * n, *[TOTAL] * 3], repeatRows=1, hAlign="LEFT", style=TableStyle(style))


def _figures(r: dict[str, Any], small: ParagraphStyle) -> list:
    f, y, unit = r["figures"], r["since_start"], "appels" if r["twice"] else "jours"
    if not f["rolls"]:
        return []
    lines = [f"<b>Moyenne du mois : {_n(f['average'])} élèves présents sur {_n(f['average_enrolled'])}.</b> {_n(f['called'])} présences possibles − {_n(f['absent'])} absences = {_n(f['present'])} présences ; "
             f"{_n(f['present'])} ÷ {f['rolls']} {unit} = {_n(f['average'])}.",
             f"Moyenne depuis la rentrée : {_n(y['average'])} élèves présents sur {_n(y['average_enrolled'])}."]
    if r["before_arrival"]:
        lines.append(f"Absences comptées avant l’arrivée des nouveaux élèves : {r['before_arrival']}.")
    if r["not_counted"]:
        lines.append(f"Élèves partis ce mois, pas comptés dans la moyenne : {r['not_counted']}.")
    if r["missing_calls"]:
        lines.append(f"Appels pas faits ce mois : {r['missing_calls']}. La moyenne compte seulement les jours où l’appel est fait.")
    return [Paragraph(line, small) for line in lines]


def _signatures(width: float) -> Table:
    return Table([["Le titulaire", "", "La direction"], ["", "", ""]], colWidths=[width * .35, width * .3, width * .35], rowHeights=[5 * mm, 13 * mm],
                 style=TableStyle([("FONTSIZE", (0, 0), (-1, -1), 9), ("ALIGN", (0, 0), (-1, -1), "CENTER"), ("TEXTCOLOR", (0, 0), (-1, -1), INK),
                                   ("LINEBELOW", (0, 1), (0, 1), .5, LINE), ("LINEBELOW", (2, 1), (2, 1), .5, LINE)]))
