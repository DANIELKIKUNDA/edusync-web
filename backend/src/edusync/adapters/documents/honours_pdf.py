"""The palmarès of a section and its tableau d'honneur, on paper (owner, 2026-12-27: « de vrais documents administratifs bien
enrichis »). The same heading as the State's bulletins, then the school. A4 upright; nothing is computed here."""
from __future__ import annotations

import html
import io
from collections.abc import Mapping
from datetime import date
from typing import Any

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import CondPageBreak, KeepTogether, PageBreak, Paragraph, SimpleDocTemplate, Spacer, TableStyle

from edusync.adapters.documents.letterhead import INK, MUTED, FitTable, brand_block, footer_canvas, full_widths
from edusync.modules.pedagogy.domain import honours as hn
from edusync.modules.pedagogy.domain import results as rs
from edusync.modules.pedagogy.domain.proclamation import column_title, place_text

WIDTH = A4[0] - 24 * mm
LINE, SOFT, NAVY, RED = colors.HexColor("#98a2b3"), colors.HexColor("#eef2f7"), colors.HexColor("#002060"), colors.HexColor("#C00000")
BASE = getSampleStyleSheet()["Normal"]
TEXT = ParagraphStyle("hn-t", parent=BASE, fontSize=9.5, leading=13.5, textColor=INK)
NOTE = ParagraphStyle("hn-n", parent=BASE, fontSize=8.5, leading=12, textColor=MUTED)
HEAD = ParagraphStyle("hn-h", parent=BASE, fontName="Helvetica-Bold", fontSize=11, leading=14, textColor=NAVY, spaceBefore=4 * mm, spaceAfter=1.5 * mm, keepWithNext=1)
STATE = ParagraphStyle("hn-s", parent=BASE, alignment=TA_CENTER, fontSize=9, leading=12, textColor=INK)
TITLE = ParagraphStyle("hn-b", parent=BASE, alignment=TA_CENTER, fontName="Helvetica-Bold", fontSize=15, leading=19, textColor=INK)
MARKED_ROWS = (("enrolled", "Inscrits"), ("left", "Abandons"), ("deceased", "Décès"), ("taking_part", "Participants"), ("unranked", "Non classés"), ("passed", "Ont réussi"),
               ("passed_after", "Ont réussi après le repêchage"), ("waiting", "Au repêchage"), ("failed", "N’ont pas réussi"))
UNMARKED_ROWS = (("enrolled", "Inscrits"), ("left", "Abandons"), ("deceased", "Décès"), ("taking_part", "Ont terminé l’année"))
SECOND_SESSION = ("passed_after", "waiting")


def _e(value: Any) -> str:
    return html.escape(str(value or ""))


def _place(place: int | None) -> str:
    return "".join(place_text(place))


def _rate(value: Any) -> str:
    return f"{rs.show_percent(value)} %" if value is not None else ""


def _grid(rows: list[list[Any]], widths: list[float], *left: int, last: bool = False, red: tuple[int, ...] = ()) -> FitTable:
    """`left`: the columns written from the left; the others are centred."""
    table = FitTable(rows, colWidths=full_widths(widths, WIDTH), repeatRows=1)
    style = [("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"), ("FONTSIZE", (0, 0), (-1, -1), 8.5), ("TEXTCOLOR", (0, 1), (-1, -1), INK), ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
             ("BACKGROUND", (0, 0), (-1, 0), NAVY), ("GRID", (0, 0), (-1, -1), .4, LINE), ("ALIGN", (0, 0), (-1, -1), "CENTER"), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
             ("TOPPADDING", (0, 0), (-1, -1), 2.5), ("BOTTOMPADDING", (0, 0), (-1, -1), 3.5), *(("ALIGN", (c, 1), (c, -1), "LEFT") for c in left), *(("TEXTCOLOR", (c, 1), (c, -1), RED) for c in red)]
    if last:
        style += [("FONTNAME", (0, -1), (-1, -1), "Helvetica-Bold"), ("BACKGROUND", (0, -1), (-1, -1), SOFT)]
    table.setStyle(TableStyle(style))
    return table


def _opening(school: Mapping[str, Any], title: str, section: hn.Section, year: str) -> list:
    where = " · ".join(x for x in (f"Province éducationnelle : {_e(school['educational_province'])}" if school.get("educational_province") else "", f"Ville : {_e(school['city'])}" if school.get("city") else "",
                                   f"Commune : {_e(school['commune'])}" if school.get("commune") else "", f"Code de l’école : {_e(school['mineduc_code'])}" if school.get("mineduc_code") else "") if x)
    lines = ["<b>RÉPUBLIQUE DÉMOCRATIQUE DU CONGO</b>", "MINISTÈRE DE L’ÉDUCATION NATIONALE ET NOUVELLE CITOYENNETÉ", *([where] if where else [])]
    return [Paragraph("<br/>".join(lines), STATE), Spacer(1, 3 * mm), brand_block(dict(school), WIDTH), Spacer(1, 6 * mm), Paragraph(_e(title), TITLE),
            Paragraph(f"SECTION {_e(section.label.upper())} — ANNÉE SCOLAIRE {_e(year)}", ParagraphStyle("hn-c", parent=TITLE, fontSize=11.5, leading=16)), Spacer(1, 4 * mm)]


def _signature(school: Mapping[str, Any], signatory: str, day: date) -> list:
    right = ParagraphStyle("hn-r", parent=TEXT, alignment=TA_CENTER, leftIndent=WIDTH / 2)
    return [Spacer(1, 8 * mm), Paragraph(f"Fait à {_e(school.get('city')) or '……………………'}, le {day:%d/%m/%Y}", right), Spacer(1, 2 * mm),
                         Paragraph(f"<b>{_e(signatory)}</b><br/>Signature et sceau de l’école", right), Spacer(1, 24 * mm)]


def _build(story: list, school: Mapping[str, Any], title: str) -> bytes:
    out = io.BytesIO()
    SimpleDocTemplate(out, pagesize=A4, leftMargin=12 * mm, rightMargin=12 * mm, topMargin=11 * mm, bottomMargin=14 * mm, title=title, author=str(school.get("name") or "")).build(
        story, canvasmaker=footer_canvas(dict(school), title))
    return out.getvalue()


def _rows(section: hn.Section, counts: Mapping[str, Mapping[str, Any]]) -> list[tuple[str, str]]:
    """The second session is only shown where there is one (never in the primary)."""
    return [(k, label) for k, label in (MARKED_ROWS if section.marked else UNMARKED_ROWS) if k not in (*SECOND_SESSION, "deceased") or counts[k]["total"]]


def _counts(section: hn.Section, counts: Mapping[str, Mapping[str, Any]]) -> FitTable:
    lines = [[label, r["girls"], r["boys"], r["total"], _rate(r["percent"])] for key, label in _rows(section, counts) for r in (counts[key],)]
    return _grid([["", "Filles", "Garçons", "Total", "Pourcentage"], *lines], [52, 22, 22, 22, 30], 0)


def _by_class(section: hn.Section) -> FitTable:
    rows = _rows(section, section.counts)
    def line(label: str, counts: Mapping[str, Mapping[str, Any]]) -> list[Any]:
        return [label, *(counts[k]["total"] for k, _label in rows), *([_rate(rs.percent(counts["passed"]["total"] + counts["passed_after"]["total"], counts["taking_part"]["total"]))] if section.marked else [])]
    heads = [Paragraph(f"<b>{x}</b>", ParagraphStyle("hn-w", parent=NOTE, alignment=TA_CENTER, fontSize=7.5, leading=9, textColor=colors.white))
             for x in ("Classe", *(label for _k, label in rows), *(["Taux de réussite"] if section.marked else []))]
    return _grid([heads, *(line(c.label, c.counts) for c in section.ready), line("Total", section.counts)], [34, *[17] * (len(heads) - 1)], 0, last=True)


def _laureates(found: list[hn.Laureate], with_class: bool = True) -> FitTable:
    rows = [["Place", "Nom, post-nom et prénom", "Sexe", *(["Classe"] if with_class else []), "Pourcentage", "Mention"],
            *([_place(x.place), x.pupil.name, x.pupil.sex or "", *([x.class_label] if with_class else []), _rate(x.pupil.percent), x.pupil.mention] for x in found)]
    return _grid(rows, [15, 66, 12, *([34] if with_class else []), 25, 25], 1)


def _missing(section: hn.Section) -> list:
    if not section.missing:
        return []
    return [Paragraph("Classes qui ne sont pas dans ce document", HEAD), *(Paragraph(f"• {_e(c.label)} : {_e(hn.WHY[c.state]).lower()}.", TEXT) for c in section.missing)]


def _pupils(outcome: str, pupils: list[hn.Pupil]) -> list:
    title = Paragraph(f"{hn.HEADINGS[outcome]} ({len(pupils)})", ParagraphStyle("hn-k", parent=HEAD, fontSize=10, spaceBefore=3 * mm))
    if outcome in (hn.LEFT, hn.DECEASED, hn.FINISHED):
        return [title, _grid([["N°", "Nom, post-nom et prénom", "Sexe"], *([n, p.name, p.sex or ""] for n, p in enumerate(pupils, 1))], [14, 140, 20], 1)]
    if outcome == hn.UNRANKED:
        return [title, _grid([["N°", "Nom, post-nom et prénom", "Sexe", "Motif"], *([n, p.name, p.sex or "", Paragraph(_e(p.note), NOTE)] for n, p in enumerate(pupils, 1))], [12, 66, 13, 85], 1)]
    noted = any(p.note for p in pupils)
    said = (lambda p: Paragraph(_e(p.note), NOTE)) if noted else (lambda p: p.mention or ("Admis par le conseil de classe" if outcome == hn.PASSED else "Échec"))
    rows = [["Place", "Nom, post-nom et prénom", "Sexe", "Maxima", "Points", "Pourcentage", "Observation"],
            *([_place(p.place), p.name, p.sex or "", p.maximum, p.total, _rate(p.percent), said(p)] for p in pupils)]
    return [title, _grid(rows, [14, 62, 12, 17, 15, 23, 46 if noted else 27], 1, red=(5,) if outcome == hn.FAILED else ())]


def _class(section: hn.Section, c: hn.ClassRoll) -> list:
    told = [f"<b>Titulaire :</b> {_e(c.titular) or '…………………………………………'}"]
    if c.proclaimed_on:
        told.append(f"<b>Résultats proclamés le</b> {date.fromisoformat(c.proclaimed_on):%d/%m/%Y}")
    if section.marked and section.column == hn.YEAR:
        told.append("Décisions du conseil de classe" if c.decided else "Délibération non encodée : la réussite suit le pourcentage (50 % au moins)")
    story: list = [Paragraph(f"CLASSE : {_e(c.label)}", ParagraphStyle("hn-l", parent=TITLE, fontSize=13, leading=17)), Spacer(1, 1.5 * mm), Paragraph(" · ".join(told), TEXT), Spacer(1, 2 * mm), _counts(section, c.counts)]
    for outcome in hn.ORDER:
        if pupils := c.of(outcome):
            story += [CondPageBreak(24 * mm), *_pupils(outcome, pupils)]
    story.append(KeepTogether([Spacer(1, 7 * mm), Paragraph(f"Le titulaire de la classe : {_e(c.titular) or '……………………………'}<br/>Signature", TEXT), Spacer(1, 14 * mm)]))
    return story


def palmares_pdf(school: Mapping[str, Any], section: hn.Section, year: str, signatory: str, today: date) -> bytes:
    title = f"PALMARÈS {column_title(section.column, section.structure)}"
    story = _opening(school, title, section, year)
    story += [Paragraph("1. Synthèse de la section", HEAD), _counts(section, section.counts), Paragraph("2. Synthèse par classe", HEAD), _by_class(section)]
    if best := section.best():
        story += [CondPageBreak(40 * mm), Paragraph("3. Les meilleurs élèves de la section", HEAD), _laureates(best)]
    story += _missing(section)
    n, pupils = len(section.ready), section.counts["enrolled"]["total"]
    for c in section.ready:
        story += [PageBreak(), *_class(section, c)]
    story.append(KeepTogether([Paragraph("Clôture du palmarès", HEAD), Paragraph(f"Le présent palmarès porte sur {n} classe{'s' if n > 1 else ''} et {pupils} élève{'s' if pupils > 1 else ''} inscrit{'s' if pupils > 1 else ''}. "
              + ("Il est établi d’après les résultats proclamés à l’école." if section.marked else "La maternelle ne donne ni points ni classement : il porte les enfants qui ont terminé l’année."), TEXT), *_signature(school, signatory, today)]))
    return _build(story, school, f"{title.capitalize()} — {section.label}")


def honour_roll_pdf(school: Mapping[str, Any], section: hn.Section, year: str, signatory: str, today: date) -> bytes:
    """Only those who succeeded are named: the sheet is made to be put on the wall."""
    title = f"TABLEAU D’HONNEUR {column_title(section.column, section.structure)}"
    story = _opening(school, title, section, year)
    story += [Paragraph("Les meilleurs élèves de la section", HEAD), _laureates(section.best())]
    for group, found in section.best_by_group():
        story += [CondPageBreak(30 * mm), Paragraph(f"Les meilleurs — {_e(group)}", HEAD), _laureates(found)]
    story += [CondPageBreak(40 * mm), Paragraph("Les premiers de chaque classe", HEAD)]
    for c in section.ready:
        if found := c.best():
            story += [CondPageBreak(24 * mm), Paragraph(_e(c.label), ParagraphStyle("hn-m", parent=HEAD, fontSize=9.5, textColor=INK, spaceBefore=2 * mm)), _laureates(found, with_class=False)]
    story += [*_missing(section), Spacer(1, 4 * mm), Paragraph("Les élèves de classes différentes sont comparés d’après leur pourcentage ; à pourcentage égal, la place est la même.", NOTE), KeepTogether(_signature(school, signatory, today))]
    return _build(story, school, f"Tableau d’honneur — {section.label}")
