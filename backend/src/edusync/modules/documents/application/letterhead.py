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
from reportlab.pdfbase.pdfmetrics import stringWidth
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
    # date and page together on the right: a long title never meets them (2026-12-19)
    right = f"Imprimé le {printed}   ·   Page {page} / {pages}"
    c.drawRightString(w - 8 * mm, 4 * mm, right)
    c.drawString(8 * mm, 4 * mm, fit_text(left, "Helvetica", 7, w - 22 * mm - c.stringWidth(right, "Helvetica", 7)))
    c.restoreState()


def full_widths(weights: Sequence[float], usable: float) -> list[float]:
    """Column widths that fill the usable width exactly, in proportion to ``weights``."""
    total = float(sum(weights)) or 1.0
    return [usable * float(w) / total for w in weights]


def fit_text(value: Any, font: str, size: float, width: float) -> str:
    """The text as it is when it fits in ``width``, else cut with « … » — measured, never a number of characters."""
    value = str(value if value is not None else "")
    if stringWidth(value, font, size) <= width:
        return value
    while value and stringWidth(value + "…", font, size) > width:
        value = value[:-1]
    return value.rstrip() + "…"


def _wrap(value: str, font: str, size: float, width: float) -> str:
    """Lines no wider than ``width``: cut between words, and inside a word only when the word alone is too long."""
    out: list[str] = []
    for line in value.split("\n"):
        current = ""
        for word in line.split(" "):
            trial = f"{current} {word}" if current else word
            if stringWidth(trial, font, size) <= width:
                current = trial
                continue
            if current:
                out.append(current)
            while len(word) > 1 and stringWidth(word, font, size) > width:
                n = len(word)
                while n > 1 and stringWidth(word[:n], font, size) > width:
                    n -= 1
                out.append(word[:n]); word = word[n:]
            current = word
        out.append(current)
    return "\n".join(out)


class FitTable(Table):
    """A table whose text never runs over the next column (owner, 2026-12-19: « il y a surcharge » — the long matricules of a
    school were printed over the names). Plain text is measured with the real font: its column grows, taking the room from
    the columns that have some to spare; what still does not fit goes to the next line. The total width never changes."""

    _fitted = False

    def _calc(self, availWidth, availHeight):
        if not self._fitted:
            self._fitted = True
            self._fit()
        return super()._calc(availWidth, availHeight)

    def _fit(self) -> None:
        widths = list(self._colWidths or [])
        if not widths or any(not isinstance(w, (int, float)) for w in widths):
            return
        rows, cols = len(self._cellvalues), len(widths)
        spanned = set()
        for _op, (c0, r0), (c1, r1) in self._spanCmds:
            c0, c1, r0, r1 = c0 % cols, c1 % cols, r0 % rows, r1 % rows
            if c0 != c1:
                spanned |= {(r, c) for r in range(r0, r1 + 1) for c in range(c0, c1 + 1)}
        low, full, plain = [0.0] * cols, [0.0] * cols, []
        for r, line in enumerate(self._cellvalues):
            for c, value in enumerate(line):
                if (r, c) in spanned:
                    continue
                style = self._cellStyles[r][c]; pad = style.leftPadding + style.rightPadding + 0.5
                if isinstance(value, Paragraph):
                    low[c] = max(low[c], value.minWidth() + pad)
                elif isinstance(value, (str, int, float)) and str(value):
                    font, size = style.fontname, style.fontsize
                    plain.append((r, c, pad))
                    full[c] = max(full[c], max(stringWidth(x, font, size) for x in str(value).split("\n")) + pad)
                    low[c] = max(low[c], max(stringWidth(x, font, size) for x in str(value).split()) + pad if str(value).split() else 0)
        start = list(widths)

        def grow(target: list[float], floor: list[float]) -> None:
            want = [max(0.0, target[c] - widths[c]) for c in range(cols)]
            spare = [max(0.0, widths[c] - max(floor[c], target[c])) for c in range(cols)]
            given = min(sum(want), sum(spare))
            if given <= 0.01:
                return
            for c in range(cols):
                widths[c] += given * want[c] / sum(want) - given * spare[c] / sum(spare)

        grow(low, low)                                                       # first, no word is ever cut
        grow([max(low[c], full[c]) for c in range(cols)], [0.7 * w for w in start])   # then, one line when there is room
        self._argW = self._colWidths = widths
        for r, c, pad in plain:
            value = str(self._cellvalues[r][c]); style = self._cellStyles[r][c]; room = widths[c] - pad + 0.5
            if any(stringWidth(x, style.fontname, style.fontsize) > room + 0.1 for x in value.split("\n")):
                self._cellvalues[r][c] = _wrap(value, style.fontname, style.fontsize, room)
