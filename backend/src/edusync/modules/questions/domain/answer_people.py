"""Answers about the pupils one by one: those of an age, their names, their ages, the options they follow."""
from __future__ import annotations

from collections import Counter
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date
from decimal import Decimal
from typing import Any

from edusync.modules.questions.domain.analysis import percent, rate, tenths
from edusync.modules.questions.domain.answer import SHOWN, Answer, Row, Screen, money, number, owed_for, pupils, where
from edusync.modules.questions.domain.question import Question, SchoolClass, Wanted
from edusync.modules.questions.domain.who import age_on, said

NO_BIRTHDAY = "La date de naissance manque pour {} : je ne peux pas {} compter."


@dataclass(frozen=True, slots=True)
class Person:
    """A pupil at the school today."""
    enrollment_id: str
    name: str
    class_id: str
    class_label: str
    gender: str | None
    born: date | None


def kept(q: Question, people: Iterable[Person], today: date) -> list[Person]:
    ids = {c.id for c in q.classes}
    return [p for p in people if (not ids or p.class_id in ids) and (not q.gender or p.gender == q.gender)
            and (q.ages is None or (p.born is not None and q.ages.has(age_on(today, p.born))))]


def _without_birthday(q: Question, people: Iterable[Person]) -> tuple[str, ...]:
    ids = {c.id for c in q.classes}
    n = sum(1 for p in people if p.born is None and (not ids or p.class_id in ids) and (not q.gender or p.gender == q.gender))
    return (NO_BIRTHDAY.format(pupils(n, q.gender), "la" if n == 1 and q.gender == "F" else "le" if n == 1 else "les"),) if n else ()


def _age(p: Person, today: date) -> str:
    if p.born is None:
        return ""
    n = age_on(today, p.born)
    return f"{n} an{'s' if n > 1 else ''}"


def _names(people: Sequence[Person], today: date, named_in: Collection[str]) -> tuple[Row, ...]:
    """Only the pupils whose list this person may open."""
    return tuple(Row(p.name, p.class_label, _age(p, today)) for p in people if p.class_id in named_in)


def people(q: Question, roster: Sequence[Person], today: date, *, whole_school: bool, named_in: Collection[str]) -> Answer:
    """« Quels sont les élèves de la 8e qui ont 13 ans ? »"""
    found, at = kept(q, roster, today), where(q.place, whole_school)
    n, girls = len(found), sum(p.gender == "F" for p in found)
    who = pupils(n, q.gender)
    if q.ages:
        text = f"{who}{at} {'n’a' if not n else 'a' if n < 2 else 'ont'} {said(q.ages)}."
    else:
        text = f"{who} {'fréquente' if n < 2 else 'fréquentent'} l’école en ce moment{at}."
    rows = _names(found, today, named_in)
    if not rows and n:                                       # no right to the names: how many, class by class
        rows = tuple(Row(label, value=number(k)) for label, k in Counter(p.class_label for p in found).items())
    figures = () if q.gender or not n else (Row("Filles", value=number(girls)), Row("Garçons", value=number(sum(p.gender == "M" for p in found))))
    return Answer(text, figures, rows[:SHOWN], len(rows), _without_birthday(q, roster) if q.ages else (), Screen("STUDENTS", "Voir les élèves"))


def ages(q: Question, roster: Sequence[Person], today: date, *, whole_school: bool, named_in: Collection[str]) -> Answer:
    """« Quel est l’âge moyen ? », « qui est le plus jeune ? »: the youngest, the oldest, and how many of each age."""
    found = [(age_on(today, p.born), p) for p in kept(q, roster, today) if p.born is not None]
    at, screen = where(q.place, whole_school), Screen("STUDENTS", "Voir les élèves")
    if not found:
        return Answer(f"Aucune date de naissance n’est écrite dans les dossiers{at}.", notes=_without_birthday(q, roster), screen=screen)
    average = tenths(sum(a for a, _ in found), len(found))
    counted = sorted(Counter(a for a, _ in found).items())
    # the oldest is the one born first, not any pupil of the same age
    ends = (("Le plus jeune", max(found, key=lambda x: x[1].born)[1]), ("Le plus âgé", min(found, key=lambda x: x[1].born)[1]))
    figures = tuple(Row(label, f"{p.name} ({p.class_label})" if p.class_id in named_in else "", _age(p, today)) for label, p in ends)
    rows = tuple(Row(f"{a} an{'s' if a > 1 else ''}", value=pupils(n, q.gender), share=percent(Decimal(n), Decimal(len(found)))) for a, n in counted)
    return Answer(f"L’âge moyen est de {average} ans{at}. Les âges vont de {counted[0][0]} à {counted[-1][0]} ans.", figures, rows[:SHOWN], len(rows), _without_birthday(q, roster), screen)


def options(q: Question, classes: Sequence[SchoolClass], roster: Sequence[Person], *, whole_school: bool) -> Answer:
    """« Quelles options avons-nous ? », « combien d’élèves par option ? »"""
    rooms: dict[str, list[SchoolClass]] = {}
    for c in classes:
        if c.option and (not q.classes or c in q.classes):
            rooms.setdefault(c.option, []).append(c)
    counted = Counter(p.class_id for p in roster)
    n = len(rooms)
    rows = tuple(Row(name, f"{number(len(all_))} classe{'s' if len(all_) > 1 else ''}", pupils(sum(counted[c.id] for c in all_))) for name, all_ in sorted(rooms.items()))
    text = f"{number(n)} option{'s' if n > 1 else ''} organisée{'s' if n > 1 else ''} cette année{where(q.place, whole_school)}." if n else f"Aucune option n’est organisée cette année{where(q.place, whole_school)}."
    return Answer(text, rows=rows[:SHOWN], total_rows=n, screen=Screen("HEADCOUNTS", "Voir les effectifs"))


def share(q: Question, roster: Sequence[Person], today: date, *, whole_school: bool) -> Answer:
    """« Quel est le pourcentage de filles ? »: of the pupils of the same classes."""
    part, whole = kept(q, roster, today), kept(replace(q, gender=None, ages=None, wanted=Wanted.NUMBER), roster, today)
    at, screen = where(q.place, whole_school), Screen("HEADCOUNTS", "Voir les effectifs")
    if not whole:
        return Answer(f"Aucun élève{at}.", screen=screen)
    of = f" {'ont' if len(part) > 1 else 'a'} {said(q.ages)}" if q.ages else ""
    return Answer(f"{rate(len(part), len(whole))} : {pupils(len(part), q.gender)}{of} sur {pupils(len(whole))}{at}.", notes=_without_birthday(q, roster) if q.ages else (), screen=screen)


def unpaid_among(q: Question, reports: Mapping[str, Mapping[str, Any]], roster: Sequence[Person], today: date, *, whole_school: bool, period_order: int | None) -> Answer:
    """« Combien de filles n’ont pas payé ? »: the lines of « Qui n’a pas payé ? » of these pupils only."""
    who = {p.enrollment_id: p for p in kept(q, roster, today)}
    at, about, screen = where(q.place, whole_school), owed_for(q), Screen("UNPAID", "Voir « Qui n’a pas payé ? »", period_order)
    owed: dict[str, list[str]] = {}
    sums: dict[str, Decimal] = {}
    for currency, report in reports.items():
        for line in report["unpaid"]:
            if str(line["enrollment_id"]) in who:
                left = Decimal(str(line["remaining"]))
                owed.setdefault(str(line["enrollment_id"]), []).append(money(left, currency))
                sums[currency] = sums.get(currency, Decimal(0)) + left
    n, notes = len(owed), _without_birthday(q, roster) if q.ages else ()
    of = f" de {said(q.ages).removeprefix('de ')}" if q.ages else ""
    if not n:
        return Answer(f"{pupils(0, q.gender)}{of}{at} ne doit de l’argent{about}.", notes=notes, screen=screen)
    left = " et ".join(money(v, c) for c, v in sums.items())
    rows = tuple(Row(who[i].name, who[i].class_label, " + ".join(v)) for i, v in owed.items())
    return Answer(f"{pupils(n, q.gender)}{of}{at} {'n’est pas' if n == 1 else 'ne sont pas'} en ordre{about}. Il reste {left} à recouvrer.", rows=rows[:SHOWN], total_rows=n, notes=notes, screen=screen)
