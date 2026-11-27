"""The fiche E13 (owner, 2026-11-27): what the school sends to the national level for its 4e — the general maximum written
once at the top, then one line per pupil in the order of merit: N°, noms post-noms et prénom, total obtenu, pourcentage
(a whole number, as on the national fiche)."""
from __future__ import annotations

from datetime import date

from reportlab.lib.colors import black, white
from reportlab.lib.pagesizes import A4

from edusync.modules.pedagogy.application.proclamation_pdf import NAVY, Letterhead, _Doc


def e13_pdf(school: Letterhead, class_label: str, section_label: str, year_label: str, maximum: int, items: list[dict],
            today: date | None = None) -> bytes:
    """items: [{name, total, percent}] already in the order of the fiche."""
    d = _Doc(A4, school)
    today = today or date.today()
    x0, x1 = 50.0, 545.0
    y = d.letterhead(60, (38, 548))
    d.title(y + 10, "FICHE E13 — POINTS SCOLAIRES")
    y += 40
    d.text(72, y, "Classe :", 10.5); d.text(118, y, class_label, 10.5, "Helvetica-Bold")
    d.text(330, y, "Section :", 10.5); d.text(378, y, section_label, 10.5, "Helvetica-Bold")
    y += 22
    d.text(72, y, "Année scolaire :", 10.5); d.text(155, y, year_label, 10.5, "Helvetica-Bold")
    y += 26
    cols = [("N°", 40), ("NOMS, POST-NOMS ET PRÉNOM", 275), ("TOTAL OBTENU", 95), ("POURCENTAGE", 85)]
    rh = 19

    def head(y: float) -> float:
        x = x0
        for name, w in cols:
            d.rect(x, y, w, 24, fill=NAVY); d.text(x + w / 2, y + 15, name, 8.5, "Helvetica-Bold", white, "center"); x += w
        y += 24
        # the general maximum, written once above the totals
        d.rect(x0, y, cols[0][1] + cols[1][1], rh); d.text(x0 + 6, y + 13, "MAXIMUM GÉNÉRAL", 9.5, "Helvetica-Bold")
        d.rect(x0 + cols[0][1] + cols[1][1], y, cols[2][1], rh)
        d.text(x0 + cols[0][1] + cols[1][1] + cols[2][1] / 2, y + 13, str(maximum), 10, "Helvetica-Bold", align="center")
        d.rect(x0 + cols[0][1] + cols[1][1] + cols[2][1], y, cols[3][1], rh); d.text(x1 - cols[3][1] / 2, y + 13, "100", 10, "Helvetica-Bold", align="center")
        return y + rh
    y = head(y)
    for n, item in enumerate(items, 1):
        if y + rh > d.H - 60:
            d.c.showPage(); y = head(60)
        x = x0
        for i, (_, w) in enumerate(cols):
            d.rect(x, y, w, rh)
            value = (f"{n}", item["name"], str(item["total"]), str(item["percent"]))[i]
            if i == 1:
                d.text(x + 5, y + 13, value, 9.5)
            else:
                d.text(x + w / 2, y + 13, value, 10, color=black, align="center")
            x += w
        y += rh
    y += 40
    if y > d.H - 60:
        d.c.showPage(); y = 90
    d.text(x1, y, f"Fait à {school.city or '……………'}, le …………/…………/{today.year}", 10.5, "Times-Roman", align="right")
    d.text(x0 + 20, y + 30, "Le titulaire", 10, "Helvetica-Bold"); d.text(x1 - 20, y + 30, "Le Préfet des études", 10, "Helvetica-Bold", align="right")
    d.c.showPage()
    return d.done()
