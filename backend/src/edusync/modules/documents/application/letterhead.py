"""One school letterhead for every printed PDF (owner, 2026-12-08).

« Pourquoi ce document ne contient pas les identités de l'école, comme pour le registre par classe ? » — every PDF now opens
with the same block as the class register: logo, school name, address, phone and e-mail, motto, a line below; and every page
ends with the same footer: school — document title, « Imprimé le … », « Page i / n ». Tables use the full usable width of
the A4 page (``full_widths``) instead of shrinking to their content in the middle of a landscape sheet.
"""
from __future__ import annotations

import html
from typing import Any, Sequence

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Image, Paragraph, Spacer, Table, TableStyle
from sqlalchemy import text

from edusync.shared.infrastructure.school_time import school_now

INK = colors.HexColor("#101828")
MUTED = colors.HexColor("#344054")


def load_school_identity(conn, school_id) -> dict[str, Any]:
    """Name, contacts and logo key of the school, with its document preferences (motto, signatory, logo choice)."""
    from edusync.modules.documents.application.identity import apply_document_preferences
    row = conn.execute(text("""SELECT s.id, s.name, s.code, s.email, s.phone, s.address, s.city, s.province, b.logo_object_key
          FROM schools s LEFT JOIN school_branding b ON b.school_id = s.id WHERE s.id = :sid"""), {"sid": str(school_id)}).mappings().first()
    if not row:
        return {"name": "École"}
    return apply_document_preferences(conn, {**dict(row), "id": str(row["id"])})


def contact_lines(school: dict[str, Any]) -> list[str]:
    lines = []
    address = " - ".join(str(v) for v in (school.get("address"), school.get("city"), school.get("province")) if v)
    if address:
        lines.append(address)
    contacts = " | ".join(p for p in (f"Tél. : {school['phone']}" if school.get("phone") else "",
                                      f"E-mail : {school['email']}" if school.get("email") else "") if p)
    if contacts:
        lines.append(contacts)
    return lines


def printed_at() -> str:
    return f"{school_now():%d/%m/%Y à %H:%M}"


def brand_block(school: dict[str, Any], width: float, *, compact: bool = False) -> Table:
    """Logo + identity (name, address, phone and e-mail, motto) with a line below — the class register's block."""
    from edusync.modules.documents.application.object_store import logo_stream
    esc = lambda v: html.escape(str(v if v is not None else ""))
    base = getSampleStyleSheet()["Normal"]
    size = 8 if compact else 8.5
    ident = ParagraphStyle("lh-id", parent=base, alignment=TA_CENTER, fontSize=size, leading=size + 2.5, textColor=MUTED)
    lines = [f"<font size='{11 if compact else 13}' color='#101828'><b>{esc(school.get('name') or 'École')}</b></font>"]
    lines += [esc(x) for x in contact_lines(school)]
    if school.get("motto"):
        lines.append(f"<i>{esc(school['motto'])}</i>")
    identity = Paragraph("<br/>".join(lines), ident)
    side = (16 if compact else 20) * mm
    logo = logo_stream(school)
    brand = None
    if logo:
        try:
            brand = Table([[Image(logo, width=side, height=side), identity, ""]], colWidths=[side + 4 * mm, width - 2 * (side + 4 * mm), side + 4 * mm])
        except Exception:
            brand = None
    if brand is None:
        brand = Table([[identity]], colWidths=[width])
    brand.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("LINEBELOW", (0, 0), (-1, -1), 0.8, INK),
                               ("BOTTOMPADDING", (0, 0), (-1, -1), 6), ("TOPPADDING", (0, 0), (-1, -1), 2), ("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0)]))
    return brand


def letterhead(school: dict[str, Any], width: float, title: str = "", subtitle: str = "", *, compact: bool = False) -> list:
    """Brand block, then the document title and its context line (flowables for SimpleDocTemplate)."""
    esc = lambda v: html.escape(str(v if v is not None else ""))
    base = getSampleStyleSheet()["Normal"]
    story: list = [brand_block(school, width, compact=compact), Spacer(1, 2.5 * mm)]
    if title:
        story.append(Paragraph(esc(title), ParagraphStyle("lh-t", parent=base, alignment=TA_CENTER, fontName="Helvetica-Bold",
                                                          fontSize=11 if compact else 13, leading=14 if compact else 16, textColor=INK)))
    if subtitle:
        story.append(Paragraph(esc(subtitle), ParagraphStyle("lh-s", parent=base, alignment=TA_CENTER, fontSize=8.5, leading=11, textColor=MUTED)))
    story.append(Spacer(1, 3 * mm))
    return story


def draw_letterhead(c, school: dict[str, Any], left: float, right: float, top: float, *, compact: bool = False) -> float:
    """Same brand block on a raw reportlab canvas; returns the y just below it."""
    block = brand_block(school, right - left, compact=compact)
    _w, h = block.wrapOn(c, right - left, top)
    block.drawOn(c, left, top - h)
    return top - h - 3 * mm


def footer_canvas(school: dict[str, Any], title: str, printed: str | None = None):
    """Canvas class for ``doc.build(..., canvasmaker=...)``: footer on every page with « Page i / n »."""
    from reportlab.pdfgen import canvas as rl_canvas
    name = str(school.get("name") or "École")
    stamp = printed or printed_at()

    class Pages(rl_canvas.Canvas):
        def __init__(self, *a, **k):
            super().__init__(*a, **k)
            self._saved = []

        def showPage(self):
            self._saved.append(dict(self.__dict__))
            self._startPage()

        def save(self):
            n = len(self._saved)
            for i, state in enumerate(self._saved, 1):
                self.__dict__.update(state)
                draw_footer(self, name, title, stamp, i, n)
                super().showPage()
            super().save()

    return Pages


def draw_footer(c, school_name: str, title: str, printed: str, page: int, pages: int) -> None:
    w, _h = c._pagesize
    c.saveState()
    c.setFont("Helvetica", 7)
    c.setFillColor(MUTED)
    c.setStrokeColor(colors.HexColor("#D0D5DD"))
    c.line(8 * mm, 7.5 * mm, w - 8 * mm, 7.5 * mm)
    left = f"{school_name} — {title}" if title else school_name
    c.drawString(8 * mm, 4 * mm, left[:110])
    c.drawCentredString(w / 2, 4 * mm, f"Imprimé le {printed}")
    c.drawRightString(w - 8 * mm, 4 * mm, f"Page {page} / {pages}")
    c.restoreState()


def full_widths(weights: Sequence[float], usable: float) -> list[float]:
    """Column widths that fill the usable width exactly, in proportion to ``weights``."""
    total = float(sum(weights)) or 1.0
    return [usable * float(w) / total for w in weights]
