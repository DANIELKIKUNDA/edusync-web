"""The « FICHE DES POINTS » — the validated paper model of the parent project (docs/assets/FICHES/
fiche_de_cotation_secondaire.pdf), V2 lot 4 (owner 2026-11-22: « le modèle de la fiche de cotation pdf était déjà validé,
pour le secondaire et aussi pour le primaire »).

One sheet per class × course for the WHOLE year, exactly the paper layout: school name, « FICHE DES POINTS », CLASSE /
PROF, COURS / TITULAIRE, ANNEE SCOLAIRE / SECTION, then the grid — header row (1ère P, 2ème P, EXAM, TOT, …, TG), the
« MAXIMA » band, the « N° | NOMS POST-NOMS ET PRENOM » row carrying the maxima, one row per pupil. Secondary and CTEB:
two semesters (portrait); primary: three trimesters (landscape, same grid). Exam cells of a course without exam are
hatched, as on the official bulletins. Totals are computed (domain.results), never typed, and only when EVERY mark of
the total is there (owner 2026-11-23: a pupil with a blank gets no total — the teacher must give the missing mark first);
a missing mark — never typed or « a » — is an EMPTY cell; a mark or a total under half of its maximum is red.
Drawn on the canvas (not a flowing table) so that every line sits where it sits on paper."""
from __future__ import annotations

from io import BytesIO
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.pdfgen import canvas
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont

from edusync.modules.pedagogy.domain import results as rs

from edusync.modules import pedagogy

FONTS = Path(pedagogy.__file__).parent / "reference" / "fonts"
FONT, BOLD = "Carlito", "Carlito-Bold"                # paper: Calibri; Carlito is its free metric twin (OFL, owner OK 2026-11-23)
for _name, _file in ((FONT, "Carlito-Regular.ttf"), (BOLD, "Carlito-Bold.ttf")):
    if _name not in pdfmetrics.getRegisteredFontNames():
        pdfmetrics.registerFont(TTFont(_name, str(FONTS / _file)))
RED = colors.HexColor("#C00000")
# (column, header text, superscript) — the paper's own words
HEAD = {"P1": ("1", "ère", " P"), "P2": ("2", "ème", " P"), "P3": ("3", "ème", " P"), "P4": ("4", "ème", " P"),
        "P5": ("5", "ème", " P"), "P6": ("6", "ème", " P"), "EX1": ("EXAM", "", ""), "EX2": ("EXAM", "", ""), "EX3": ("EXAM", "", ""),
        "TOT_S1": ("TOT", "", ""), "TOT_S2": ("TOT", "", ""), "TOT_T1": ("TOT", "", ""), "TOT_T2": ("TOT", "", ""),
        "TOT_T3": ("TOT", "", ""), "TG": ("TG", "", "")}


def _hatch(c: canvas.Canvas, x: float, y: float, w: float, h: float) -> None:
    c.saveState()
    p = c.beginPath(); p.rect(x, y, w, h); c.clipPath(p, stroke=0, fill=0)
    c.setLineWidth(.6)
    step = 2.4
    i = 0.0
    while i < w:
        c.line(x + i, y, x + i, y + h); i += step
    c.restoreState()


def points_sheet_pdf(*, school_name: str, class_label: str, course_label: str, year_label: str, teacher: str, titular: str,
                     section_word: str, structure: str, line: rs.Line, pupils: list[dict], with_marks: bool) -> bytes:
    """pupils: [{name, marks: {P1..EX3: int | None}, absent: {P1..: bool}}] — present pupils only, register order."""
    columns = [code for code, _ in rs.STRUCTURES[structure]]
    page = A4 if structure == "SEMESTRIEL" else landscape(A4)
    W, H = page
    buf = BytesIO()
    c = canvas.Canvas(buf, pagesize=page, initialFontName=FONT, initialFontSize=9.5)
    c.setTitle(f"Fiche des points - {class_label} - {course_label}"); c.setAuthor(school_name)
    left, right = 30.0, W - 30.0
    name_w = (right - left) * (.36 if structure == "SEMESTRIEL" else .30)
    num_w = 22.0
    col_w = (right - left - name_w) / len(columns)
    row_h = 16.5

    def x_col(i: int) -> float:
        return left + name_w + i * col_w

    def head(y_top: float) -> float:
        c.setFont(BOLD, 13); c.drawCentredString(W / 2, y_top, school_name.upper())
        c.setFont(BOLD, 14); c.drawCentredString(W / 2, y_top - 29, "FICHE DES POINTS")
        c.setFont(BOLD, 9.5)
        mid = left + (right - left) * .53
        for n, (lab_l, val_l, lab_r, val_r) in enumerate((("CLASSE :", class_label, "PROF :", teacher),
                                                          ("COURS :", course_label, "TITULAIRE :", titular),
                                                          ("ANNEE SCOLAIRE :", year_label, "SECTION :", section_word))):
            yy = y_top - 52 - n * 22
            c.setFont(BOLD, 9.5); c.drawString(left, yy, lab_l); c.drawString(mid, yy, lab_r)
            c.setFont(FONT, 9.5)
            c.drawString(left + c.stringWidth(lab_l, BOLD, 9.5) + 4, yy, val_l[:60])
            c.drawString(mid + c.stringWidth(lab_r, BOLD, 9.5) + 4, yy, val_r[:48])
        top = y_top - 52 - 2 * 22 - 8
        # header row: column titles
        h1, h2, h3 = 17.0, 25.0, 18.0
        c.setLineWidth(.7)
        c.rect(left, top - h1 - h2 - h3, right - left, h1 + h2 + h3)
        c.line(left + name_w, top - h1, right, top - h1)                    # under the titles
        c.line(left, top - h1 - h2, right, top - h1 - h2)                   # under MAXIMA
        c.line(left + name_w, top, left + name_w, top - h1 - h2 - h3)
        c.line(left + num_w, top - h1 - h2, left + num_w, top - h1 - h2 - h3)
        for i, code in enumerate(columns):
            if i:
                c.line(x_col(i), top, x_col(i), top - h1)
                c.line(x_col(i), top - h1 - h2, x_col(i), top - h1 - h2 - h3)
            base, sup, tail = HEAD[code]
            c.setFont(BOLD, 9)
            wid = c.stringWidth(base, BOLD, 9) + c.stringWidth(sup, BOLD, 5.5) + c.stringWidth(tail, BOLD, 9)
            xx = x_col(i) + (col_w - wid) / 2
            c.drawString(xx, top - h1 + 5, base); xx += c.stringWidth(base, BOLD, 9)
            if sup:
                c.setFont(BOLD, 5.5); c.drawString(xx, top - h1 + 9, sup); xx += c.stringWidth(sup, BOLD, 5.5)
            c.setFont(BOLD, 9); c.drawString(xx, top - h1 + 5, tail)
        c.setFont(BOLD, 9.5); c.drawCentredString(left + name_w + (right - left - name_w) / 2, top - h1 - 15, "MAXIMA")
        y3 = top - h1 - h2 - h3
        c.drawString(left + 5, y3 + 5.5, "N°"); c.drawString(left + num_w + 5, y3 + 5.5, "NOMS POST-NOMS ET PRENOM")
        c.setFont(BOLD, 9)
        for i, code in enumerate(columns):
            _, mx = rs.course_cell(line, structure, code, {})
            if code.startswith("EX") and not line.has_exam:
                _hatch(c, x_col(i), y3, col_w, h3)
            elif mx:
                c.drawCentredString(x_col(i) + col_w / 2, y3 + 5.5, str(mx))
        return y3

    y = head(H - 52)
    n = 0
    for p in pupils:
        if y - row_h < 36:
            c.showPage(); y = head(H - 52)
        n += 1
        y -= row_h
        c.setLineWidth(.7)
        c.rect(left, y, right - left, row_h)
        c.line(left + num_w, y, left + num_w, y + row_h); c.line(left + name_w, y, left + name_w, y + row_h)
        for i in range(1, len(columns)):
            c.line(x_col(i), y, x_col(i), y + row_h)
        c.setFont(FONT, 9.5); c.setFillColor(colors.black)
        c.drawString(left + 4, y + 5, str(n))
        name = p["name"]
        while c.stringWidth(name, FONT, 9.5) > name_w - num_w - 8 and len(name) > 4:
            name = name.rstrip("…")[:-1].rstrip() + "…"
        c.drawString(left + num_w + 4, y + 5, name)
        for i, code in enumerate(columns):
            if code.startswith("EX") and not line.has_exam:
                _hatch(c, x_col(i), y, col_w, row_h); continue
            if not with_marks:
                continue
            value, mx = rs.course_cell(line, structure, code, p.get("marks", {}))
            if mx <= 0:
                continue
            if value is not None:                         # a missing mark (never typed, or « a ») stays an empty cell
                c.setFillColor(RED if rs.is_red(value, mx) else colors.black)
                c.setFont(BOLD if code in ("TOT_S1", "TOT_S2", "TOT_T1", "TOT_T2", "TOT_T3", "TG") else FONT, 9.5)
                c.drawCentredString(x_col(i) + col_w / 2, y + 5, str(value))
            c.setFillColor(colors.black)
    c.showPage(); c.save()
    return buf.getvalue()
