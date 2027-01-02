"""Answers in percent: the money that has come in of the money expected, the presence, the dropouts."""
from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from decimal import Decimal
from typing import Any

from edusync.modules.questions.domain.analysis import percent, rate
from edusync.modules.questions.domain.answer import CURRENCY_SAID, SHOWN, Answer, Row, Screen, money, number, owed_for, pupils, where
from edusync.modules.questions.domain.period import Period
from edusync.modules.questions.domain.question import Question



def _share(part: Any, whole: Any) -> int:
    return percent(Decimal(str(part)), Decimal(str(whole)))


def _sum(lines: Iterable[Mapping[str, Any]], key: str) -> Decimal:
    return sum((Decimal(str(x[key])) for x in lines), Decimal(0))


def recovery(q: Question, reports: Mapping[str, Mapping[str, Any]], *, whole_school: bool, period_order: int | None) -> Answer:
    """Money and pupils are said apart: half of the pupils in order is not half of the money."""
    ids, at, about = {c.id for c in q.classes}, where(q.place, whole_school), owed_for(q)
    screen = Screen("RECOVERY", "Voir le recouvrement", period_order)
    found = {c: [x for x in r["classes"] if x["concerned"] and (not ids or str(x["class_id"]) in ids)] for c, r in reports.items()}
    found = {c: lines for c, lines in found.items() if lines}
    if not found:
        return Answer(f"Aucun frais à payer{about}{at}.", screen=screen)
    said, figures, rows = [], [], []
    for currency, lines in found.items():
        expected, collected = _sum(lines, "expected"), _sum(lines, "collected")
        concerned, in_order = sum(x["concerned"] for x in lines), sum(x["in_order"] for x in lines)
        tail = f" ({CURRENCY_SAID[currency]})" if len(found) > 1 else ""
        said.append(f"{rate(collected, expected)}{tail} : {money(collected, currency)} payés sur {money(expected, currency)} attendus")
        figures += [Row(f"Reste à payer{tail}", value=money(_sum(lines, "remaining"), currency)),
                    Row(f"Élèves en ordre{tail}", f"{number(in_order)} sur {number(concerned)}", rate(in_order, concerned))]
        ranked = sorted(lines, key=lambda x: (Decimal(str(x["collected"])) / Decimal(str(x["expected"])) if Decimal(str(x["expected"])) else Decimal(0), x["label"]))
        rows += [Row(x["label"], f"{number(x['in_order'])} en ordre sur {number(x['concerned'])}{f' · {CURRENCY_SAID[currency]}' if len(found) > 1 else ''}",
                     rate(x["collected"], x["expected"]), _share(x["collected"], x["expected"])) for x in ranked]
    notes = ("Les classes qui ont le moins payé sont en premier.",) if len(rows) > len(found) else ()
    return Answer(f"Le taux de recouvrement{about}{at} est de {' ; '.join(said)}.", tuple(figures), tuple(rows[:SHOWN]), len(rows), notes, screen)


def attendance(q: Question, report: Mapping[str, Any], period: Period, *, whole_school: bool) -> Answer:
    ids, at, screen = {c.id for c in q.classes}, where(q.place, whole_school), Screen("ATTENDANCE", "Voir les présences")
    if report.get("closed"):
        return Answer(f"Il n’y a pas classe {period.said} : {report['closed']}.", screen=screen)
    lines = [c for c in report["classes"] if not ids or str(c["class_id"]) in ids]
    called, missing = sum(c["called"] for c in lines), sum(c["missing_calls"] for c in lines)
    if not called:
        return Answer(f"Aucun appel n’a été fait {period.said}{at}. Je ne peux donc pas donner ce taux.", screen=screen)
    key, name = next((k, n) for code, k, n in (("LATE", "late", "de retard"), ("ABSENT", "absent", "d’absence"), ("PRESENT", "present", "de présence")) if code in q.events)
    n = sum(c[key] for c in lines)
    rows = tuple(Row(c["label"], f"{number(c[key])} sur {number(c['called'])}", rate(c[key], c["called"]), _share(c[key], c["called"])) for c in lines if c["called"])
    notes = (f"{number(missing)} appel{'s' if missing > 1 else ''} pas encore fait{'s' if missing > 1 else ''} : le taux peut changer.",) if missing else ()
    return Answer(f"Le taux {name} est de {rate(n, called)} {period.said}{at} : {number(n)} sur {number(called)} élèves appelés.", rows=rows[:SHOWN], total_rows=len(rows), notes=notes, screen=screen)


_GONE = (("ABANDON", "abandoned", "d’abandon"), ("TRANSFER", "transferred", "de transfert"), ("DEATH", "deceased", "de décès"))


def departures(q: Question, rows: Sequence[Any], *, whole_school: bool) -> Answer:
    named = {(c.section_label, c.label) for c in q.classes}
    lines = [r for r in rows if not named or (r.section, r.label) in named]
    of = lambda g: g.female if q.gender == "F" else g.male if q.gender == "M" else g.total                         # noqa: E731
    enrolled = sum(of(r.enrolled) for r in lines)
    said = [f"{name} est de {rate(n, enrolled)} ({number(n)} sur {pupils(enrolled, q.gender)} inscrit{'e' if q.gender == 'F' else ''}{'s' if enrolled > 1 else ''})"
            for code, group, name in _GONE if code in q.events for n in [sum(of(getattr(r, group)) for r in lines)]]
    return Answer(f"Depuis le début de l’année{where(q.place, whole_school)}, le taux {' ; celui '.join(said)}.", screen=Screen("HEADCOUNTS", "Voir les effectifs"))
