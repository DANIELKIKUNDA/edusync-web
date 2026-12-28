"""The month of an organisation on one page, for a meeting: the figures of its screens side by side, nothing is computed here."""
from __future__ import annotations

from typing import Any
from xml.sax.saxutils import escape

from reportlab.lib.pagesizes import A4
from reportlab.platypus import Paragraph

from edusync.adapters.documents.letterhead import letterhead
from edusync.adapters.documents.organisation_attendance import MONTHS
from edusync.adapters.documents.organisation_figures import SIDE, _n
from edusync.adapters.documents.organisation_work import day, printed, styles, table

SHOWN_ALERTS = 8


def report_pdf(d: dict[str, Any]) -> bytes:
    year, month, _day = d["on"].split("-")
    width, owner, title = A4[0] - 2 * SIDE, {"name": d["organisation"]}, f"Rapport du mois — {MONTHS[int(month) - 1]} {year}"
    head, note = styles()
    figures, calls, money, work = d["figures"], d["attendance"], d["money"], d["work"]
    story = letterhead(owner, width, title, f"Au {day(d['on'])}", compact=True)
    story += [Paragraph("Ce mois en quelques mots", head), *(Paragraph(f"• {s}", note) for s in _words(d))]
    story += [Paragraph("Les écoles", head), _schools(figures, calls, work, width)]
    if money:
        story += [Paragraph("L’argent", head), _money(money, width)]
    if d["alerts"]:
        story += [Paragraph("À regarder", head), *(Paragraph(f"• <b>{escape(a['school']['name'])}</b> : {escape(a['title'])}. {escape(a['body'])}", note) for a in d["alerts"][:SHOWN_ALERTS])]
        if len(d["alerts"]) > SHOWN_ALERTS:
            story.append(Paragraph(f"Et {len(d['alerts']) - SHOWN_ALERTS} autres alertes, à lire dans EduSync.", note))
    story += [Paragraph(f"Non compté — {escape(m['name'])} : {m['why'][0].lower()}{m['why'][1:]}.", note) for m in figures["missing"]]
    return printed(story, owner, title)


def _words(d: dict[str, Any]) -> list[str]:
    total, calls, work = d["figures"]["total"], d["attendance"], d["work"]
    said = [f"{_n(total['pupils']['total'])} élèves à l’école : {_n(total['pupils']['girls'])} filles et {_n(total['pupils']['boys'])} garçons, dans {_n(total['classes'])} classes."]
    if "dropouts" in total:
        said.append(f"Abandons depuis la rentrée : {_n(total['dropouts']['total'])}, soit {_n(total['dropout_rate'])} % des inscrits.")
    if calls:
        t = calls["total"]
        said.append(f"Absences du mois : {_n(t['absence_rate'])} % des élèves appelés. Appels faits : {_n(t['calls'])} sur {_n(t['expected'])}." if t["calls"] else "Aucun appel fait dans EduSync ce mois.")
    if work["danger"]:
        said.append(f"Élèves en danger, avec beaucoup d’absences et un échec : {_n(work['danger']['both'])}.")
    said.append(f"Écoles qui ont fini tout leur travail dans EduSync : {_n(work['up_to_date'])} sur {_n(work['schools'])}.")
    return said


def _schools(figures: dict[str, Any], calls: dict[str, Any] | None, work: dict[str, Any], width: float):
    moves, absent, left = figures["movements"], {x["code"]: x for x in calls["by_school"]} if calls else {}, {x["id"]: x for x in work["by_school"]}

    def row(x: dict[str, Any], name: str, code: str) -> list[str]:
        seen = calls["total"] if calls and not code else absent.get(code)
        rate = "—" if not seen or seen["absence_rate"] is None else f"{_n(seen['absence_rate'])} %"
        danger = work["danger"] if not code else (left.get(code) or {}).get("danger")
        return [name, _n(x["classes"]), _n(x["pupils"]["total"]), *([_n(x["dropouts"]["total"])] if moves else []), *([rate] if calls else []), *([_n(danger["both"]) if danger else "—"] if work["danger"] else []),
                _n(left[code]["to_finish"]) if code in left else ("" if not code else "—")]
    rows = [["École", "Classes", "Élèves", *(["Abandons"] if moves else []), *(["Absences"] if calls else []), *(["En danger"] if work["danger"] else []), "Travaux à finir"],
            *(row(x, x["label"], x["code"]) for x in figures["by_school"]), row(figures["total"], "Total", "")]
    return table(rows, [50, 15, 15, *([18] if moves else []), *([18] if calls else []), *([18] if work["danger"] else []), 24], width)


def _money(money: dict[str, Any], width: float):
    def rows(x: dict[str, Any], name: str) -> list[list[str]]:
        month = {r["currency"]: r["month"] for r in x["received"]}
        fees = {f["currency"]: f for f in x["fees"]}
        return [[name, c, _amount(month.get(c)), _amount(fees[c]["late"]) if c in fees else "—", f"{_n(fees[c]['rate'])} %" if c in fees and fees[c]["rate"] is not None else "—"] for c in dict.fromkeys([*month, *fees])]
    return table([["École", "Monnaie", "Reçu ce mois", "En retard", "Payé"], *(r for x in money["by_school"] for r in rows(x, x["label"])), *rows(money["total"], "Total")], [54, 18, 32, 32, 18], width)


def _amount(value: str | None) -> str:
    if value is None:
        return "—"
    whole, _dot, cents = value.partition(".")
    return f"{int(whole):,}".replace(",", " ") + (f",{cents}" if cents.strip("0") else "")
