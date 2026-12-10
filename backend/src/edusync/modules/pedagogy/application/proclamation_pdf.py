"""V2 lot 4e — the class « LISTE DE PROCLAMATION DES RÉSULTATS » and the section « SYNTHÈSE DES RÉSULTATS » (parent project:
PROCL-TPL-01 / SYN-TPL-01, sources docs/assets/bulletins_sources/LISTE DE PROCLAMATION.pdf and resultat_synthese.pdf).

Same blocks, same order, same colours as the school's paper models: the school's letterhead (name, address, city, logo),
the underlined title, class / section / titular, the statistics by sex (Filles, Garçons, Total, Pourcentage — Inscrits,
Abandons, Participants, Non classés, Réussite, Échec), the ranking (place, name, sex, maxima, points, percentage,
observation), then the « NON CLASSÉS » with their motive, « Fait à …, le …/…/… ». The synthesis: the same statistics for
the whole section, then one line per class (F, G, T of each count) and the TG line, the signatory of the direction.

The renderer never computes: places, totals, percentages and statistics come from domain.results (parent rule)."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from io import BytesIO
from typing import Any

from reportlab.lib.colors import HexColor, black, white
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.utils import ImageReader, simpleSplit
from reportlab.pdfgen import canvas

from edusync.modules.pedagogy.domain import results as rs

BROWN = HexColor("#806000")        # header of the statistics table (paper model)
SHADE = HexColor("#8EAADB")        # the « Inscrits / Pourcentage » cell, the « TG / CLASSES » cell
NAVY = HexColor("#002060")         # header of the ranking
RED = HexColor("#C00000")
STAT_ROWS = (("inscrits", "Inscrits"), ("abandons", "Abandons"), ("participants", "Participants"),
             ("non_classes", "Non classés"), ("reussite", "Réussite"), ("echec", "Échec"))
ORD = {1: "1er", 2: "2e", 3: "3e"}
ORD_F = {1: "1ère", 2: "2e", 3: "3e", 4: "4e", 5: "5e", 6: "6e"}


@dataclass
class Letterhead:
    name: str = ""
    address: str = ""
    city: str = ""
    logo: Any = None                       # BytesIO of the school's stored logo, or None


@dataclass
class ClassProclamation:
    class_label: str
    section_label: str
    titular: str
    results: list[rs.PupilResult] = field(default_factory=list)
    statistics: dict = field(default_factory=dict)


def column_title(column: str, structure: str) -> str:
    """« DU 1er SEMESTRE », « DE LA 2e PÉRIODE », « DE L'EXAMEN DU 1er TRIMESTRE », « DE FIN D'ANNÉE »."""
    if column == "TG":
        return "DE FIN D'ANNÉE"
    n = int(column[-1])
    if column.startswith("P"):
        return f"DE LA {ORD_F[n]} PÉRIODE"
    if column.startswith("TOT_S"):
        return f"DU {ORD[n]} SEMESTRE"
    if column.startswith("TOT_T"):
        return f"DU {ORD[n]} TRIMESTRE"
    return f"DE L'EXAMEN DU {ORD[n]} {'TRIMESTRE' if structure == 'TRIMESTRIEL' else 'SEMESTRE'}"


def observation(percent) -> str:
    """The « OBSERVATION » of the list (owner 2026-11-26, option 2): the mention of the percentage, the scale of the bulletin's
    « Application » — Excellent from 80 %, Très bien 70 %, Bien 60 %, Assez bien 50 %, under 50 % « Échec » (in red)."""
    if percent is None:
        return ""
    for floor, label in ((80, "Excellent"), (70, "Très bien"), (60, "Bien"), (50, "Assez bien")):
        if percent >= floor:
            return label
    return "Échec"


def place_text(place: int | None) -> tuple[str, str]:
    """« 1 » + « ère », « 2 » + « ème » — the place as the paper model writes it (number, small raised suffix)."""
    if place is None:
        return "", ""
    return str(place), "ère" if place == 1 else "ème"


def _percent(row: dict) -> str:
    p = row.get("percent")
    return "" if p is None else f"{rs.show_percent(p) if not isinstance(p, str) else p} %"


class _Doc:
    def __init__(self, pagesize, school: Letterhead):
        self.buf = BytesIO()
        self.c = canvas.Canvas(self.buf, pagesize=pagesize)
        self.W, self.H = pagesize
        self.school = school

    def text(self, x, y, s, size=9, font="Helvetica", color=black, align="left"):
        c = self.c
        c.setFillColor(color); c.setFont(font, size)
        {"left": c.drawString, "center": c.drawCentredString, "right": c.drawRightString}[align](x, self.H - y, s)

    def rect(self, x, y, w, h, fill=None, stroke=True, width=.6):
        c = self.c
        c.setLineWidth(width); c.setStrokeColor(black)
        if fill is not None:
            c.setFillColor(fill)
        c.rect(x, self.H - y - h, w, h, stroke=1 if stroke else 0, fill=1 if fill is not None else 0)

    def line(self, x0, y0, x1, y1, width=.6, color=black):
        self.c.setLineWidth(width); self.c.setStrokeColor(color); self.c.line(x0, self.H - y0, x1, self.H - y1)

    def letterhead(self, y: float, rule_x: tuple[float, float]) -> float:
        """The school's name, address, city and logo, then the thick rule (paper model)."""
        s, mid = self.school, self.W / 2
        for line in (s.name.upper(), s.address.upper(), f"VILLE DE {s.city.upper()}" if s.city else ""):
            if line:
                self.text(mid, y, line, 10.5, "Helvetica-Bold", align="center"); y += 17
        if s.logo is not None:
            try:
                img = ImageReader(s.logo)
                iw, ih = img.getSize()
                h = 58; w = h * iw / ih
                self.c.drawImage(img, mid - w / 2, self.H - y - h, w, h, mask="auto")
                y += h + 4
            except Exception:  # noqa: BLE001 — a damaged logo never blocks the document
                pass
        self.line(rule_x[0], y + 2, rule_x[1], y + 2, 2.2)
        return y + 10

    def title(self, y, s, size=12):
        self.text(self.W / 2, y, s, size, "Helvetica", align="center")
        w = self.c.stringWidth(s, "Helvetica", size)
        self.line(self.W / 2 - w / 2, y + 2, self.W / 2 + w / 2, y + 2, .7)

    def stats_table(self, x0: float, y: float, widths: list[float], stats: dict, h: float = 19) -> float:
        heads = ["", "Filles", "Garçons", "Total", "POURCENTAGE"]
        x = x0
        for w, head in zip(widths, heads):
            self.rect(x, y, w, h + 2, fill=BROWN)
            self.text(x + w / 2, y + h - 5, head, 9.5, "Helvetica-Bold", white, "center"); x += w
        y += h + 2
        for key, label in STAT_ROWS:
            row = stats.get(key, {})
            x = x0
            for i, w in enumerate(widths):
                shade = SHADE if key == "inscrits" and i == 4 else None
                self.rect(x, y, w, h, fill=shade)
                self.c.setFillColor(black)
                val = (label, str(row.get("F", "")), str(row.get("G", "")), str(row.get("T", "")), "" if key == "inscrits" else _percent(row))[i]
                self.text(x + 5 if i == 0 else x + w / 2, y + h - 6, val, 9.5, align="left" if i == 0 else "center"); x += w
            y += h
        return y

    def done(self) -> bytes:
        self.c.save()
        return self.buf.getvalue()


def proclamation_pdf(school: Letterhead, data: ClassProclamation, title: str, year_label: str, today: date | None = None) -> bytes:
    d = _Doc(A4, school)
    today = today or date.today()
    x0, x1 = 42.0, 566.0
    y = d.letterhead(60, (38, 548))
    d.title(y + 10, f"LISTE DE PROCLAMATION DES RÉSULTATS {title}")
    y += 40
    d.text(72, y, "Classe :", 10.5); d.text(118, y, data.class_label, 10.5, "Helvetica-Bold")
    d.text(360, y, "Section :", 10.5); d.text(410, y, data.section_label, 10.5, "Helvetica-Bold")
    y += 26
    d.text(72, y, "Titulaire :", 10.5); d.text(128, y, data.titular or "…………………………………………", 10.5, "Helvetica-Bold" if data.titular else "Helvetica")
    d.text(x1, y, f"Année scolaire {year_label}", 9, align="right")
    y = d.stats_table(54, y + 14, [100, 100, 100, 104, 94], data.statistics) + 24

    cols = [("PLACE", 50), ("NOM ET POST-NOM", 180), ("SEXE", 36), ("MAXIMA", 52), ("POINTS\nOBTENUS", 70), ("POURCENTAGE", 62), ("OBSERVATION", 74)]
    rh = 20.5

    def head(y: float) -> float:
        x = x0
        for name, w in cols:
            d.rect(x, y, w, 31, fill=NAVY)
            parts = name.split("\n")
            for k, part in enumerate(parts):
                size = 9.5 if name == "NOM ET POST-NOM" else 7.5
                d.text(x + w / 2, y + 12 + k * 10 + (6 if len(parts) == 1 and name == "NOM ET POST-NOM" else 0), part, size, "Helvetica-Bold", white, "center")
            x += w
        return y + 31

    ranked = [r for r in data.results if r.status == "CLASSE"]
    y = head(y)
    for r in ranked:
        if y + rh > d.H - 40:
            d.c.showPage(); y = head(60)
        x = x0
        number, suffix = place_text(r.place)
        values = ["", r.name, r.sex or "", str(r.maximum), str(r.total), f"{rs.show_percent(r.percent)} %", observation(r.percent)]
        for i, ((_, w), v) in enumerate(zip(cols, values)):
            d.rect(x, y, w, rh)
            if i == 0:
                d.text(x + 6, y + 14, number, 10)
                d.text(x + 7 + d.c.stringWidth(number, "Helvetica", 10), y + 9, suffix, 6.5)
            elif i == 1:
                size = 9.5 if d.c.stringWidth(v, "Helvetica", 9.5) < w - 8 else 8
                d.text(x + 4, y + 14, v, size)
            else:
                red = (i == 5 and not r.success) or (i == 6 and not r.success)
                d.text(x + w / 2, y + 14, v, 9.5, color=RED if red else black, align="center")
            x += w
        y += rh

    nc = [r for r in data.results if r.status == "NON_CLASSE"]
    if nc:
        y += 26
        if y + 60 > d.H - 40:
            d.c.showPage(); y = 60
        d.text(d.W / 2, y, "NON CLASSÉS", 9.5, align="center"); y += 10
        ncols = [("N°", 50), ("NOMS, POST-NOMS ET PRÉNOMS", 222), ("SEXE", 36), ("MOTIFS", 216)]

        def nc_head(y: float) -> float:
            x = x0
            for name, w in ncols:
                d.rect(x, y, w, 15); d.text(x + w / 2, y + 11, name, 8.5, align="center"); x += w
            return y + 15
        y = nc_head(y)
        for n, r in enumerate(nc, 1):
            motive = simpleSplit(r.motive or "Cote manquante", "Helvetica", 8, ncols[3][1] - 8)
            h = max(15, 4 + 10 * len(motive))
            if y + h > d.H - 40:
                d.c.showPage(); y = nc_head(60)
            x = x0
            for i, (_, w) in enumerate(ncols):
                d.rect(x, y, w, h)
                if i == 0:
                    d.text(x + w / 2, y + 11, f"{n}.", 8.5, align="center")
                elif i == 1:
                    d.text(x + 4, y + 11, r.name, 8.5)
                elif i == 2:
                    d.text(x + w / 2, y + 11, r.sex or "", 8.5, align="center")
                else:
                    for k, part in enumerate(motive):
                        d.text(x + 4, y + 11 + 10 * k, part, 8)
                x += w
            y += h
    y += 46
    if y > d.H - 60:
        d.c.showPage(); y = 90
    d.text(x1 - 20, y, f"Fait à {school.city or '……………'}, le …………/…………/{today.year}", 11, "Times-Roman", align="right")
    d.c.showPage()
    return d.done()


def synthesis_pdf(school: Letterhead, section_label: str, year_label: str, title: str, rows: list[tuple[str, dict]], total: dict,
                  signatory: str, today: date | None = None) -> bytes:
    """rows: (class label, statistics of the class) in the school's class order; total: the statistics of the section."""
    d = _Doc(landscape(A4), school)
    x0 = 70.0
    y = d.letterhead(56, (100, d.W - 100))
    d.title(y + 8, f"SYNTHÈSE DES RÉSULTATS {title}")
    y += 38
    d.text(x0, y, "Section :", 10.5); d.text(x0 + 46, y, section_label, 10.5, "Helvetica-Bold")
    d.text(d.W - 260, y, "Année scolaire :", 10.5); d.text(d.W - 178, y, year_label, 10.5, "Helvetica-Bold")
    y += 28
    d.text(d.W / 2, y, "1.  SYNTHÈSE GLOBALE", 11.5, "Helvetica-Bold", align="center")
    y = d.stats_table(x0, y + 12, [108, 115, 120, 176, 182], total, h=19) + 30
    d.text(d.W / 2, y, "2.  SYNTHÈSE PAR CLASSES", 11.5, "Helvetica-Bold", align="center")
    y += 20
    groups = ["INSCRITS", "ABANDONS", "PARTICIPANTS", "NON CLASSÉS", "RÉUSSITES", "ÉCHECS"]
    keys = [k for k, _ in STAT_ROWS]
    wn, wc, wsub = 38, 62, 33.4
    rh = 13

    def head(y: float) -> float:
        d.rect(x0, y, wn, 2 * rh); d.text(x0 + 4, y + 10, "N°", 8, "Helvetica-Bold")
        d.rect(x0 + wn, y, wc, 2 * rh); d.text(x0 + wn + 4, y + 10, "CLASSES", 8, "Helvetica-Bold")
        x = x0 + wn + wc
        for g in groups:
            d.rect(x, y, 3 * wsub, rh); d.text(x + 1.5 * wsub, y + 10, g, 8, "Helvetica-Bold", align="center")
            for k, s in enumerate("FGT"):
                d.rect(x + k * wsub, y + rh, wsub, rh); d.text(x + k * wsub + wsub / 2, y + rh + 10, s, 8, "Helvetica-Bold", align="center")
            x += 3 * wsub
        return y + 2 * rh

    def line(y: float, first: str, label: str, stats: dict, bold: bool, shade: bool) -> None:
        font = "Helvetica-Bold" if bold else "Helvetica"
        d.rect(x0, y, wn, rh); d.text(x0 + 4, y + 10, first, 8, "Helvetica-Bold")
        d.rect(x0 + wn, y, wc, rh, fill=SHADE if shade else None); d.c.setFillColor(black); d.text(x0 + wn + 4, y + 10, label, 8)
        x = x0 + wn + wc
        for key in keys:
            for s in "FGT":
                d.rect(x, y, wsub, rh); d.text(x + wsub / 2, y + 10, str(stats.get(key, {}).get(s, "")), 8, font, align="center"); x += wsub

    y = head(y)
    for n, (label, stats) in enumerate(rows, 1):
        if y + rh > d.H - 40:
            d.c.showPage(); y = head(60)
        line(y, str(n), label, stats, True, False); y += rh
    if y + rh > d.H - 40:
        d.c.showPage(); y = head(60)
    line(y, "TG", "", total, True, True); y += rh
    y += 40
    if y > d.H - 80:
        d.c.showPage(); y = 80
    d.text(d.W - x0, y, f"Fait à {school.city or '……'}, le ……………………", 9, align="right")
    d.text(d.W / 2, y + 24, signatory or "Préfet / Directeur des études : …………………………………", 9, align="center")
    d.text(d.W / 2, y + 44, "Signature", 9, align="center")
    d.c.showPage()
    return d.done()


def sum_statistics(tables: list[dict]) -> dict:
    """The statistics of a section: the counts added class by class, the percentages recomputed on the totals (same bases
    as domain.results.statistics: abandons and participants over the inscrits, the others over the participants)."""
    out: dict[str, dict] = {}
    for key, _ in STAT_ROWS:
        out[key] = {s: sum(t.get(key, {}).get(s, 0) for t in tables) for s in ("F", "G", "T")}
    base = {"inscrits": None, "abandons": "inscrits", "participants": "inscrits", "non_classes": "participants", "reussite": "participants", "echec": "participants"}
    for key, over in base.items():
        whole = out[over]["T"] if over else 0
        out[key]["percent"] = rs.percent(out[key]["T"], whole) if over and whole else None
    return out


# ---------------------------------------------------------------------------------------------- lot 4g: the archived list
def _stat_json(stats: dict) -> dict:
    out = {}
    for key, row in stats.items():
        out[key] = {k: (str(v) if k == "percent" and v is not None else v) for k, v in row.items()} if isinstance(row, dict) else row
    return out


def to_snapshot(doc: ClassProclamation, title: str, year_label: str, school: Letterhead, proclaimed_on: date) -> dict:
    """The list as it was read to the pupils (owner 2026-11-26: « une fois la proclamation passée on n'y revient plus »)."""
    return {"version": 1, "title": title, "year": year_label, "date": proclaimed_on.isoformat(),
            "school": {"name": school.name, "address": school.address, "city": school.city},
            "class": doc.class_label, "section": doc.section_label, "titular": doc.titular, "statistics": _stat_json(doc.statistics),
            "results": [{"student_id": r.student_id, "name": r.name, "sex": r.sex, "status": r.status, "total": r.total, "maximum": r.maximum,
                         "percent": str(r.percent) if r.percent is not None else None, "place": r.place, "missing": r.missing, "success": r.success}
                        for r in doc.results if r.status != "ABANDON"]}


def from_snapshot(snap: dict, logo: Any = None) -> bytes:
    """The same PDF again, from the archive — never from today's marks."""
    from decimal import Decimal
    stats = {k: ({kk: (Decimal(vv) if kk == "percent" and vv is not None else vv) for kk, vv in v.items()} if isinstance(v, dict) else v)
             for k, v in snap["statistics"].items()}
    results = [rs.PupilResult(r["student_id"], r["name"], r["sex"], r["status"], r["total"], r["maximum"],
                              Decimal(r["percent"]) if r["percent"] is not None else None, r["place"], list(r["missing"]), r["success"])
               for r in snap["results"]]
    s = snap["school"]
    return proclamation_pdf(Letterhead(s["name"], s["address"], s["city"], logo), ClassProclamation(snap["class"], snap["section"], snap["titular"], results, stats),
                            snap["title"], snap["year"], date.fromisoformat(snap["date"]))
