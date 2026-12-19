"""PDF of the weekly / monthly report (owner, 2026-11-19): the letter first (same sentences as the e-mail), then the
recovery by class of the reader's scope. Same visual identity as the direction recovery report."""
from __future__ import annotations
from edusync.shared.infrastructure.school_time import school_fmt

from decimal import Decimal
from io import BytesIO
from typing import Any
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from edusync.modules.finance_recovery.application.direction_report_document import BLEU, CEL, ENT, FOND, GRIS, PETIT, T1, T2, TRAIT, TX
from edusync.modules.finance_recovery.domain.digest import Digest, money, paragraphs, pct, title
from edusync.modules.documents.application.letterhead import FitTable


def _cash_section(story: list[Any], cash_in: dict[str, Any] | None, cur: str, title_suffix: str = "") -> None:
    """Entries, outflows and net of ONE currency, then every movement (FC and USD never mixed)."""
    cash = cash_in or {}
    movements = cash.get("movements") or []
    if cash:
        story += [Spacer(1, 5 * mm), Paragraph("Justification des mouvements de caisse" + title_suffix, T2),
                  Paragraph("Les entrées et les sorties ci-dessous expliquent le solde de la période. "
                            "Les annulations, remboursements et dépenses sont présentés comme sorties.", PETIT)]
        summary = [[Paragraph(h, ENT) for h in ("Devise", "Total des entrées", "Total des sorties", "Solde net")],
                   ["FC" if cur == "CDF" else cur, money(cash.get("entries"), cur),
                    money(cash.get("outflows"), cur), money(cash.get("net"), cur)]]
        st = FitTable(summary, colWidths=[34 * mm, 45 * mm, 45 * mm, 45 * mm], repeatRows=1)
        st.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), BLEU), ("GRID", (0, 0), (-1, -1), .4, TRAIT),
                                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, FOND]),
                                ("FONTSIZE", (0, 1), (-1, -1), 8.5), ("ALIGN", (1, 1), (-1, -1), "RIGHT"),
                                ("VALIGN", (0, 0), (-1, -1), "MIDDLE")]))
        story.append(st)
    if movements:
        story += [Spacer(1, 3 * mm)]
        data = [[Paragraph(h, ENT) for h in ("Date", "Sens", "Opération / justification", "Référence", "Montant")]]
        for row in movements:
            at = row.get("at")
            day = row.get("d")
            stamp = (day.strftime("%d/%m/%Y") if hasattr(day, "strftime") else str(day or ""))
            if hasattr(at, "strftime"):
                stamp += " " + school_fmt(at)
            detail = " — ".join(str(x) for x in (row.get("operation"), row.get("party"), row.get("reason")) if x)
            data.append([stamp, "Entrée" if row.get("direction") == "ENTREE" else "Sortie",
                         Paragraph(escape(detail or "—"), CEL), row.get("reference") or "—",
                         money(row.get("amount"), cur)])
        ledger = FitTable(data, colWidths=[29 * mm, 18 * mm, 67 * mm, 28 * mm, 27 * mm], repeatRows=1)
        ledger.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), BLEU), ("GRID", (0, 0), (-1, -1), .35, TRAIT),
                                    ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, FOND]),
                                    ("FONTSIZE", (0, 1), (-1, -1), 7.2), ("ALIGN", (-1, 1), (-1, -1), "RIGHT"),
                                    ("VALIGN", (0, 0), (-1, -1), "TOP"), ("TEXTCOLOR", (0, 1), (-1, -1), GRIS)]))
        story.append(ledger)


def digest_pdf(*, digest: Digest, greeting: str, classes: list[dict[str, Any]], signature: str, school: dict[str, Any] | None = None) -> bytes:
    from edusync.modules.documents.application.letterhead import letterhead, footer_canvas, full_widths
    school = school or {"name": digest.school_name}
    out = BytesIO(); usable = A4[0] - 36 * mm
    doc = SimpleDocTemplate(out, pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm, topMargin=12 * mm, bottomMargin=16 * mm,
                            title=title(digest), author="EduSync")
    story: list[Any] = [*letterhead(school, usable), Paragraph(escape(title(digest)), T1), Spacer(1, 3 * mm),
                        Paragraph(escape(digest.scope_label.capitalize() if digest.scope_label else "Toute l’école"), PETIT), Spacer(1, 5 * mm),
                        Paragraph(escape(greeting), TX)]
    for heading, text in paragraphs(digest):
        story.append(Paragraph((f"<b>{escape(heading)} :</b> " if heading else "") + escape(text), TX))
    story += [Spacer(1, 2 * mm), Paragraph(escape(signature), TX)]
    rows = [r for r in classes if Decimal(str(r.get("expected") or 0)) > 0]
    if rows:
        story += [Spacer(1, 4 * mm), Paragraph("Recouvrement par classe depuis la rentrée", T2)]
        data = [[Paragraph(h, ENT) for h in ("Classe", "Élèves", "Attendu", "Rentré", "Reste", "Taux")]]
        for r in sorted(rows, key=lambda x: Decimal(str(x.get("recovery_rate") or 0))):
            data.append([Paragraph(escape(str(r.get("class_label") or r.get("label") or "")), CEL), str(r.get("debtors") or 0),
                         money(r.get("expected"), digest.currency), money(r.get("regularized_total"), digest.currency),
                         money(r.get("remaining"), digest.currency), pct(r.get("recovery_rate"))])
        t = FitTable(data, colWidths=full_widths([44, 16, 30, 30, 30, 18], usable), repeatRows=1)
        t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), BLEU), ("GRID", (0, 0), (-1, -1), .4, TRAIT),
                               ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, FOND]), ("FONTSIZE", (0, 1), (-1, -1), 8.5),
                               ("ALIGN", (1, 1), (-1, -1), "RIGHT"), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                               ("TEXTCOLOR", (1, 1), (-1, -1), GRIS)]))
        story.append(t)
    _cash_section(story, digest.cash, digest.currency)
    for other_cur, other in sorted((digest.other_cash or {}).items()):
        _cash_section(story, other, other_cur, " — " + ("FC" if other_cur == "CDF" else other_cur))
    story += [Spacer(1, 4 * mm), Paragraph("Rapport produit automatiquement par EduSync à partir des encaissements, des inscriptions "
                                           "et des mouvements d’élèves enregistrés. Les montants sont nets des annulations.", PETIT)]
    doc.build(story, canvasmaker=footer_canvas(school, title(digest)))
    return out.getvalue()
