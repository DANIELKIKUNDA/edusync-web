"""The « EXAMEN D'ETAT » frame of the 4e bulletins — ONE frame for every section (owner 2026-12-20: « pas de repêchage en
4e sur tous les bulletins … la partie exetat doit être identique à tous les bulletins »).

The State's pages differ by misprints: « Examen de repêchage » above the frame (coupe et couture), the « % » row before the
« M.EC » row (électricité), no « M.EC » (nutrition), the boxes of the code at another place (arts plastiques). The printed
text of the frame is taken off the page and the same frame is drawn in its place, the model being the State's 4e scientifique."""
from __future__ import annotations

from functools import lru_cache

from pypdf import PageObject, PdfReader, PdfWriter
from pypdf.generic import ContentStream, NameObject
from reportlab.lib import colors
from reportlab.pdfgen import canvas

INK, RED = colors.HexColor("#14286E"), colors.HexColor("#C00000")
Box = tuple[float, float, float, float]                          # x0, top, x1, bottom — from the top left corner
# the words under the marks: distance from the top of the frame
WORDS = ((85, "Pour le contrôle"), (99, "Le ……/……/……"), (121, "Nom et signature"), (131, "du Chef de Centre"), (181, "Code du Centre"),
         (243, "Diplôme (1)"), (254, "avec ………… %"), (268, "A échoué (1)"), (295, "Pour témoignage"), (311, "Le ……/……/……"),
         (333, "Le Chef"), (343, "d’Etablissement"), (368, "Sceau de l’Ecole"))
TITLE, HEADS, MEC, PERCENT = 24, 42, 54.5, 67                    # the lines of the small table
CODE_BOXES = 5


def draw_exam_frame(c: canvas.Canvas, page_height: float, box: Box, marks: tuple[int, int, int] | None, centre_code: str) -> None:
    """marks = (points obtained, general maximum, percent) once the E13 is applied; the code of the centre in its boxes."""
    x0, top, x1, bottom = box
    width = x1 - x0
    size = min(8.6, width * .104)
    left, right = x0 + 3, x1 - 3
    label_end, points_end = x0 + width * .235, x0 + width * .645

    def y(offset: float) -> float:
        return page_height - top - offset

    def text(offset: float, words: str, x: float, font_size: float = size, font: str = "Times-Roman", color=colors.black, center: bool = False) -> None:
        c.setFillColor(color); c.setFont(font, font_size)
        (c.drawCentredString if center else c.drawString)(x, y(offset), words)

    c.setFillColor(colors.white); c.rect(x0, page_height - bottom, width, bottom - top, stroke=0, fill=1)
    c.setFillColor(colors.black)
    c.rect(x0, y(HEADS), label_end - x0, HEADS - TITLE, stroke=0, fill=1)
    c.rect(points_end, y(PERCENT), x1 - points_end, PERCENT - MEC, stroke=0, fill=1)
    c.setStrokeColor(colors.black); c.setLineWidth(.9)
    for offset in (TITLE, HEADS, MEC, PERCENT):
        c.line(x0, y(offset), x1, y(offset))
    for x in (label_end, points_end):
        c.line(x, y(TITLE), x, y(PERCENT))

    points_x, max_x, label_x = (label_end + points_end) / 2, (points_end + x1) / 2, (x0 + label_end) / 2
    text(15, "EXAMEN D’ETAT", (x0 + x1) / 2, size + .4, "Times-Bold", center=True)
    text(TITLE + 8, "Points", points_x, size - 1.6, "Times-Bold", center=True)
    text(TITLE + 15.3, "obtenus", points_x, size - 1.6, "Times-Bold", center=True)
    text(TITLE + 12, "MAX.", max_x, size - 1.2, "Times-Bold", center=True)
    text(MEC - 3.8, "M.EC", label_x, size - 2, "Times-Bold", center=True)
    text(PERCENT - 3.8, "%", label_x, size - .6, center=True)
    for offset, words in WORDS:
        text(offset, words, left)
    text(222, "RESULTAT FINAL", left, size - .4, "Times-Bold")
    c.setLineWidth(.5); c.setDash(.6, 1.8)
    for offset in (148, 162):                                    # the dotted lines of the name and the signature
        c.line(left, y(offset), right, y(offset))
    c.setDash()
    cell = min(13.2, (right - left) / CODE_BOXES)
    c.setLineWidth(.6)
    for i in range(CODE_BOXES):
        c.rect(left + i * cell, y(200), cell, 13, stroke=1, fill=0)

    if marks:
        points, maximum, percent = marks
        text(MEC - 3.4, str(points), points_x, 8.5, "Times-Bold", INK, center=True)
        text(MEC - 3.4, str(maximum), max_x, 8.5, "Times-Bold", INK, center=True)
        text(PERCENT - 3.4, str(percent), points_x, 8.5, "Times-Bold", RED if percent < 50 else INK, center=True)
    code = centre_code.replace(" ", "")
    if code and len(code) <= CODE_BOXES:
        for i, ch in enumerate(code):
            text(196.6, ch, left + (i + .5) * cell, 9, "Times-Bold", INK, center=True)
    elif code:                                                   # longer than the boxes: written across them, never cut
        wide = CODE_BOXES * cell - 2
        fit = min(9, 9 * wide / c.stringWidth(code, "Times-Bold", 9))
        text(196.6, code, left + CODE_BOXES * cell / 2, fit, "Times-Bold", INK, center=True)


def _times(m: tuple, n: tuple) -> tuple:
    a, b, c, d, e, f = m
    g, h, i, j, k, o = n
    return (a * g + b * i, a * h + b * j, c * g + d * i, c * h + d * j, e * g + f * i + k, e * h + f * j + o)


def _without_text(page: PageObject, boxes: tuple[Box, ...]) -> PageObject:
    """The page without the words printed in these zones (the drawing and the background stay as they are)."""
    writer = PdfWriter()
    out = writer.add_page(page)
    height = float(out.mediabox.height)
    stream = ContentStream(out.get_contents(), writer)
    ctm, stack, tm, line, leading = (1, 0, 0, 1, 0, 0), [], (1, 0, 0, 1, 0, 0), (1, 0, 0, 1, 0, 0), 0.0
    kept = []
    for operands, op in stream.operations:
        if op == b"q":
            stack.append(ctm)
        elif op == b"Q" and stack:
            ctm = stack.pop()
        elif op == b"cm":
            ctm = _times(tuple(float(v) for v in operands), ctm)
        elif op == b"BT":
            tm = line = (1, 0, 0, 1, 0, 0)
        elif op == b"Tm":
            tm = line = tuple(float(v) for v in operands)
        elif op == b"TL":
            leading = float(operands[0])
        elif op in (b"Td", b"TD"):
            tm = line = _times((1, 0, 0, 1, float(operands[0]), float(operands[1])), line)
            if op == b"TD":
                leading = -float(operands[1])
        elif op == b"T*":
            tm = line = _times((1, 0, 0, 1, 0, -leading), line)
        elif op in (b"Tj", b"TJ"):
            at = _times(tm, ctm)
            x, down = at[4], height - at[5]
            if any(b[0] <= x <= b[2] and b[1] <= down <= b[3] for b in boxes):
                continue
        kept.append((operands, op))
    stream.operations = kept
    out[NameObject("/Contents")] = writer._add_object(stream)
    return out


@lru_cache(maxsize=32)
def page_without_text(path: str, page: int, boxes: tuple[Box, ...]) -> PageObject:
    return _without_text(PdfReader(path).pages[page - 1], boxes)
