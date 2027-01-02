"""The answers about several schools: one figure, then school by school. A school that cannot be read is named, never counted as zero."""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from decimal import Decimal
from typing import Any

from edusync.modules.questions.domain.analysis import percent, rate, tenths
from edusync.modules.questions.domain.answer import CURRENCY_SAID, Answer, Row, money, number, pupils
from edusync.modules.questions.domain.network import NetworkQuestion, School
from edusync.modules.questions.domain.question import Span, Topic, Wanted
from edusync.modules.questions.domain.who import Ages, said

Line = tuple[School, int, int]                       # the school, its figure, out of how many


def _at(q: NetworkQuestion) -> str:
    place = f" en {q.question.place}" if q.question.place and not q.question.place.startswith(("primaire", "secondaire")) else f" au {q.question.place}" if q.question.place else ""
    return f"{place}{f' ({q.where})' if q.where else ''}"


def _places(s: School) -> str:
    return " · ".join(dict.fromkeys(p for p in s.places[:3] if p))


def schools_said(n: int) -> str:
    return f"{number(n)} école{'s' if n > 1 else ''}" if n else "Aucune école"


def _unread(missing: Sequence[tuple[str, str]], asked: Sequence[School]) -> tuple[str, ...]:
    names = {s.name for s in asked}
    return tuple(f"{name} n’est pas comptée : {why[:1].lower()}{why[1:]}." for name, why in missing if name in names)


def _ranked(q: NetworkQuestion, lines: list[Line]) -> list[Line]:
    if q.rank is None:
        return sorted(lines, key=lambda x: (-x[1], x[0].name))
    return sorted(lines, key=lambda x: (x[1] if q.rank == "LEAST" else -x[1], x[0].name))


def _first(q: NetworkQuestion, lines: list[Line], what: str) -> str:
    """« Le Lycée Mapendo a le plus d’élèves : 812. » Schools with the same figure are all named."""
    best = [s.name for s, n, _ in lines if n == lines[0][1]]
    names = " et ".join(filter(None, (", ".join(best[:-1]), best[-1])))
    return f"{names} {'a' if len(best) == 1 else 'ont'} le {'plus' if q.rank == 'MOST' else 'moins'} {what} : {number(lines[0][1])}."


def schools(q: NetworkQuestion, found: Sequence[School], missing: Sequence[tuple[str, str]]) -> Answer:
    what = ""
    if q.narrowed:
        place = q.question.place
        the = "la " if place.startswith("maternelle") else "le " if place.startswith(("primaire", "secondaire")) else ""
        what = f" {'n’organise' if not found else 'organise' if len(found) == 1 else 'organisent'} {the}{place}"
    rows = tuple(Row(s.name, _places(s), "" if s.active else "Suspendue") for s in sorted(found, key=lambda s: s.name))
    text = f"{schools_said(len(found))}{f' ({q.where})' if q.where else ''}{what}."
    return Answer(text, rows=rows, total_rows=len(rows), notes=_unread(missing, q.schools) if q.narrowed else ())


def headcount(q: NetworkQuestion, lines: list[Line], girls: int, boys: int, missing: Sequence[tuple[str, str]], without_birthday: int = 0) -> Answer:
    asked, kept = q.question, [x for x in _ranked(q, lines) if x[1] or q.rank == "LEAST"]
    n = sum(x[1] for x in lines)
    of_age = f" {'n’a' if not n else 'a' if n == 1 else 'ont'} {said(asked.ages)}" if asked.ages else ""
    rows = tuple(Row(s.name, _places(s), number(k), percent(Decimal(k), Decimal(n)) if n else None) for s, k, _ in kept)
    figures = () if asked.gender or not n else (Row("Filles", rate(girls, n), number(girls)), Row("Garçons", rate(boys, n), number(boys)))
    what = {"F": "de filles", "M": "de garçons"}.get(asked.gender or "", "d’élèves") + (f" de {said(asked.ages).removeprefix('de ')}" if asked.ages else "") + _at(q)
    if asked.wanted is Wanted.RATE:
        whole = sum(x[2] for x in lines)
        text = f"{rate(n, whole)} : {pupils(n, asked.gender)}{of_age} sur {pupils(whole)}{_at(q)}."
        rows = tuple(Row(s.name, f"{number(k)} sur {number(w)}", rate(k, w), percent(Decimal(k), Decimal(w))) for s, k, w in kept if w)
    elif q.rank and kept:
        text = _first(q, kept, what)
    else:
        across = f", dans {schools_said(len([x for x in kept if x[1]])).lower()}" if len(q.schools) > 1 else ""
        text = f"{pupils(n, asked.gender)}{_at(q)}{of_age}{across}." if n else f"{pupils(0, asked.gender)}{_at(q)}{of_age}."
    notes = ((f"La date de naissance manque pour {pupils(without_birthday)} : je ne peux pas {'le' if without_birthday == 1 else 'les'} compter.",) if without_birthday else ()) + _unread(missing, q.schools)
    return Answer(text, figures, rows, len(rows), notes)


def ages(q: NetworkQuestion, counted: Mapping[int, int], without: int, missing: Sequence[tuple[str, str]]) -> Answer:
    whole = sum(counted.values())
    notes = ((f"La date de naissance manque pour {pupils(without)}.",) if without else ()) + _unread(missing, q.schools)
    if not whole:
        return Answer(f"Aucune date de naissance n’est écrite dans les dossiers{_at(q)}.", notes=notes)
    average = tenths(sum(a * n for a, n in counted.items()), whole)
    rows = tuple(Row(said(Ages(a, a)), value=pupils(n, q.question.gender), share=percent(Decimal(n), Decimal(whole))) for a, n in sorted(counted.items()))
    return Answer(f"L’âge moyen est de {average} ans{_at(q)}. Les âges vont de {min(counted)} à {max(counted)} ans.", rows=rows, total_rows=len(rows), notes=notes)


def departures(q: NetworkQuestion, lines: list[tuple[School, int, int, int]], missing: Sequence[tuple[str, str]]) -> Answer:
    """lines: the school, its dropouts, its transfers, its pupils enrolled."""
    asked = q.question
    both = "ABANDON" in asked.events and "TRANSFER" in asked.events
    pick = lambda x: (x[1] if "ABANDON" in asked.events else 0) + (x[2] if "TRANSFER" in asked.events else 0)              # noqa: E731
    one, many = ("départ", "départs") if both else ("abandon", "abandons") if "ABANDON" in asked.events else ("transfert", "transferts")
    kept = _ranked(q, [(s, pick((s, a, t, e)), e) for s, a, t, e in lines])
    n, enrolled = sum(x[1] for x in kept), sum(x[2] for x in kept)
    kept = [x for x in kept if x[1] or q.rank == "LEAST"]
    rows = tuple(Row(s.name, f"{rate(k, e)} des élèves inscrits", number(k), percent(Decimal(k), Decimal(e))) for s, k, e in kept)
    if q.rank and kept:
        text = _first(q, kept, f"d’{many}" if many[0] == "a" else f"de {many}")
    else:
        text = f"{f'{number(n)} {many if n > 1 else one}' if n else f'Aucun {one}'} depuis le début de l’année{_at(q)}, soit {rate(n, enrolled)} de {pupils(enrolled)} inscrit{'s' if enrolled > 1 else ''}."
    return Answer(text, rows=rows, total_rows=len(rows), notes=_unread(missing, q.schools))


def classes(q: NetworkQuestion, lines: list[Line], missing: Sequence[tuple[str, str]]) -> Answer:
    kept, n = [x for x in _ranked(q, lines) if x[1]], sum(x[1] for x in lines)
    text = _first(q, kept, "de classes") if q.rank and kept else f"{number(n)} classe{'s' if n > 1 else ''}{_at(q)}, dans {schools_said(len(kept)).lower()}."
    return Answer(text, rows=tuple(Row(s.name, _places(s), number(k)) for s, k, _ in kept), total_rows=len(kept), notes=_unread(missing, q.schools))


def options(q: NetworkQuestion, by_option: Mapping[str, tuple[int, int]], missing: Sequence[tuple[str, str]]) -> Answer:
    """by_option: how many schools, how many pupils."""
    n = len(by_option)
    rows = tuple(Row(name, schools_said(s), pupils(p)) for name, (s, p) in sorted(by_option.items()))
    return Answer(f"{number(n)} option{'s' if n > 1 else ''} organisée{'s' if n > 1 else ''}{_at(q)}." if n else f"Aucune option n’est organisée{_at(q)}.", rows=rows, total_rows=n, notes=_unread(missing, q.schools))


_SPAN_KEY = {None: ("today", "aujourd’hui"), Span.TODAY: ("today", "aujourd’hui"), Span.WEEK: ("week", "cette semaine"), Span.MONTH: ("month", "ce mois"), Span.YEAR: ("year", "depuis la rentrée")}


def received(q: NetworkQuestion, dues: Mapping[str, Sequence[Any]], closed: int) -> Answer:
    key, when = _SPAN_KEY[q.question.span]
    sums, rows = {}, []
    for s in q.schools:
        amounts = {d.currency: Decimal(d.received[key]) for d in dues.get(s.id, ()) if q.question.currency in (None, d.currency)}
        for c, v in amounts.items():
            sums[c] = sums.get(c, Decimal(0)) + v
        if any(amounts.values()):
            rows.append((Row(s.name, _places(s), " + ".join(money(v, c) for c, v in amounts.items() if v)), amounts))
    said_ = " et ".join(money(v, c) for c, v in sums.items() if v) or money(0, q.question.currency or "CDF")
    rows.sort(key=lambda x: (-x[1].get("CDF", Decimal(0)), -x[1].get("USD", Decimal(0))))
    return Answer(f"Vos écoles ont encaissé {said_} {when}{_at(q)}.", rows=tuple(r for r, _ in rows), total_rows=len(rows), notes=_not_open(closed))


def recovery(q: NetworkQuestion, dues: Mapping[str, Sequence[Any]], closed: int) -> Answer:
    said_, figures, rows = [], [], []
    currencies = [c for c in ("CDF", "USD") if q.question.currency in (None, c)]
    for c in currencies:
        lines = [(s, d) for s in q.schools for d in dues.get(s.id, ()) if d.currency == c and Decimal(d.expected) > 0]
        if not lines:
            continue
        expected, settled = (sum((Decimal(getattr(d, k)) for _, d in lines), Decimal(0)) for k in ("expected", "settled"))
        said_.append(f"{rate(settled, expected)} ({CURRENCY_SAID[c]}) : {money(settled, c)} payés sur {money(expected, c)} attendus")
        figures.append(Row(f"Reste à payer ({CURRENCY_SAID[c]})", value=money(expected - settled, c)))
        ranked = sorted(lines, key=lambda x: (Decimal(x[1].settled) / Decimal(x[1].expected) * (-1 if q.rank == "MOST" else 1), x[0].name))
        rows += [Row(s.name, f"Reste {money(Decimal(d.expected) - Decimal(d.settled), c)}", rate(d.settled, d.expected), percent(Decimal(d.settled), Decimal(d.expected))) for s, d in ranked]
    if not said_:
        return Answer(f"Aucun frais échu à payer{_at(q)}.", notes=_not_open(closed))
    text = f"Le taux de recouvrement sur les frais échus à ce jour{_at(q)} est de {' ; '.join(said_)}."
    if q.rank and rows:
        text = f"{rows[0].title} a le taux de recouvrement le plus {'élevé' if q.rank == 'MOST' else 'faible'} : {rows[0].value}. " + text
    return Answer(text, tuple(figures), tuple(rows), len(rows), _not_open(closed))


def _not_open(closed: int) -> tuple[str, ...]:
    return (f"{number(closed)} école{'s' if closed > 1 else ''} sans chiffres d’argent : pas comptée{'s' if closed > 1 else ''}.",) if closed else ()


CAN = {Topic.HEADCOUNT: {"gender", "ages", "classes"}, Topic.CLASSES: {"classes"}, Topic.OPTIONS: {"classes"}, Topic.DEPARTURES: {"classes"}, Topic.RECOVERY: {"currency"}, Topic.RECEIVED: {"currency", "span"}}
SPANS = {Topic.HEADCOUNT: (None, Span.TODAY, Span.YEAR), Topic.RECEIVED: tuple(_SPAN_KEY)}
LIMITS = {"gender": "filles / garçons", "ages": "l’âge", "classes": "une classe ou une option", "currency": "une monnaie", "month": "un mois précis", "span": "cette période", "events": "les décès"}


def beyond(q: NetworkQuestion) -> tuple[str, ...]:
    """What is asked and cannot be honoured for several schools: refused aloud, never dropped."""
    a = q.question
    can = CAN.get(a.topic, set())
    asked = {"gender": a.gender, "ages": a.ages, "classes": a.classes, "currency": a.currency, "month": a.month}
    out = [LIMITS[k] for k, v in asked.items() if v and k not in can]
    if a.span not in SPANS.get(a.topic, (None, Span.TODAY, Span.YEAR)):
        out.append(LIMITS["span"])
    return tuple(out + ([LIMITS["events"]] if "DEATH" in a.events else []))
