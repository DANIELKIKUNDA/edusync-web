"""The small papers the school cuts and hands over: eight per A4 sheet, one per parent."""
from __future__ import annotations

import io

import segno
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas

from edusync.modules.documents.application.letterhead import fit_text

INK, MUTED, BLUE, LINE = colors.HexColor("#101828"), colors.HexColor("#344054"), colors.HexColor("#0b4fb3"), colors.HexColor("#98a2b3")
COLUMNS, ROWS = 2, 4


def entry_link(app_url: str, phone: str, code: str) -> str:
    """The part after # stays in the parent's phone: it is never sent to a server nor written in its journals."""
    return f"{app_url.rstrip('/')}/parents#{phone.lstrip('+')}-{code.replace(' ', '')}"


def _phone(value: str) -> str:
    return f"+243 {value[4:6]} {value[6:9]} {value[9:]}" if value.startswith("+243") and len(value) == 13 else value


def _paper(c: canvas.Canvas, x: float, y: float, w: float, h: float, school: str, app_url: str, p: dict) -> None:
    left, right, top = x + 6 * mm, x + w - 6 * mm, y + h - 7 * mm
    c.setStrokeColor(LINE); c.setLineWidth(.5); c.setDash(2, 2); c.rect(x, y, w, h); c.setDash()
    size = 23 * mm

    def line(value: str, offset: float, font: str = "Helvetica", points: float = 8.5, color=INK, room: float = right - left):
        c.setFillColor(color); c.setFont(font, points); c.drawString(left, top - offset * mm, fit_text(value, font, points, room))

    line(school, 0, "Helvetica-Bold", 9.5)
    line("EduSync Parents : suivez votre enfant sur votre téléphone", 4.5, color=MUTED, points=7.5)
    line(p["guardian"], 11, "Helvetica-Bold", 10)
    line("Enfant" + ("s" if len(p["children"]) > 1 else "") + " : " + ", ".join(p["children"]), 15.5, points=8)
    beside = right - left - size - 3 * mm
    line("Votre téléphone", 22, color=MUTED, points=7, room=beside)
    line(_phone(p["phone"]), 26, "Helvetica-Bold", 11, room=beside)
    line("Votre code", 31.5, color=MUTED, points=7, room=beside)
    line(p["code"], 37, "Courier-Bold", 17, BLUE, beside)
    c.drawImage(_qr(entry_link(app_url, p["phone"], p["code"])), right - size, top - 40 * mm, size, size)
    address = app_url.split("//", 1)[-1].rstrip("/") + "/parents"
    line(f"1. Ouvrez {address} (ou scannez le carré)", 45, points=7.5)
    line("2. Tapez votre téléphone et ce code", 49, points=7.5)
    line("3. Choisissez votre mot de passe", 53, points=7.5)
    line(f"Code personnel, à usage unique, valable jusqu’au {p['until']:%d/%m/%Y}. Ne le donnez à personne.", 58, color=MUTED, points=6.5)


def _qr(value: str):
    from reportlab.lib.utils import ImageReader
    out = io.BytesIO()
    segno.make(value, error="m").save(out, kind="png", scale=6, border=1)
    out.seek(0)
    return ImageReader(out)


def papers_pdf(*, school: str, app_url: str, papers: list[dict]) -> bytes:
    out = io.BytesIO()
    c = canvas.Canvas(out, pagesize=A4)
    c.setTitle("Codes des parents"); c.setAuthor(school)
    width, height = (A4[0] - 16 * mm) / COLUMNS, (A4[1] - 16 * mm) / ROWS
    for n, paper in enumerate(papers):
        place = n % (COLUMNS * ROWS)
        if n and not place:
            c.showPage()
        _paper(c, 8 * mm + place % COLUMNS * width, A4[1] - 8 * mm - (place // COLUMNS + 1) * height, width, height, school, app_url, paper)
    c.save()
    return out.getvalue()
