"""The answer to a question: one sentence, its figures, the names, and the screen that shows the same thing."""
from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date
from decimal import Decimal
from typing import Any

from edusync.modules.questions.domain.period import Period
from edusync.modules.questions.domain.question import Question, SchoolClass, Topic, Wanted
from edusync.modules.questions.domain.vocabulary import MONTH_LABEL, MONTHS, SHOWN_AS
from edusync.modules.questions.domain.words import plain

SHOWN = 30                                       # names given with the answer; the screen has them all
_CURRENCY = {"CDF": "FC", "USD": "USD"}


@dataclass(frozen=True, slots=True)
class Row:
    title: str
    detail: str = ""
    value: str = ""


@dataclass(frozen=True, slots=True)
class Screen:
    """Where the same figure is shown. The application of the school opens it, with the right of the person."""
    key: str                                     # UNPAID | CASH | HEADCOUNTS | ATTENDANCE | STUDENTS | CHECKOUT…
    label: str
    period_order: int | None = None
    student_id: str | None = None


@dataclass(frozen=True, slots=True)
class Answer:
    sentence: str
    figures: tuple[Row, ...] = ()
    rows: tuple[Row, ...] = ()
    total_rows: int = 0
    notes: tuple[str, ...] = ()
    screen: Screen | None = None
    understood: bool = True


# ------------------------------------------------------------------------------------------------------------- wording
def number(n: int) -> str:
    return f"{n:,}".replace(",", " ")


def money(amount: Any, currency: str) -> str:
    v = Decimal(str(amount or 0)).quantize(Decimal("0.01"))
    whole, cents = f"{v:,.2f}".replace(",", " ").split(".")
    return f"{whole}{'' if cents == '00' else ',' + cents} {_CURRENCY[currency]}"


def pupils(n: int, gender: str | None = None) -> str:
    one, many = {"F": ("fille", "filles"), "M": ("garçon", "garçons")}.get(gender or "", ("élève", "élèves"))
    return f"{number(n)} {one if n < 2 else many}" if n else f"Aucun{'e' if gender == 'F' else ''} {one}"


def where(place: str, whole_school: bool) -> str:
    if place:
        return f" au {place}" if place.startswith(("primaire", "secondaire")) else f" en {place}"
    return "" if whole_school else " dans vos classes"


def owed_for(q: Question) -> str:
    """« pour septembre », « pour le minerval de septembre », « sur tous les frais échus »."""
    month = MONTH_LABEL.get(q.month or 0, "")
    of = f" {'d’' if month[:1] in 'ao' else 'de '}{month}" if month else ""
    if q.fee:
        return f" pour « {q.fee.label} »{of}"
    return f" pour {month}" if month else " sur les frais échus à ce jour"


# --------------------------------------------------------------------------------------------------------------- money
def _within(items: Iterable[Mapping[str, Any]], classes: Sequence[SchoolClass]) -> list[Mapping[str, Any]]:
    ids = {c.id for c in classes}
    return [x for x in items if not ids or str(x["class_id"]) in ids]


def _by_currency(reports: Mapping[str, Mapping[str, Any]], q: Question) -> dict[str, dict[str, Any]]:
    out = {}
    for currency, report in reports.items():
        classes = _within(report["classes"], q.classes)
        concerned = sum(c["concerned"] for c in classes)
        if concerned:
            out[currency] = {"concerned": concerned, "in_order": sum(c["in_order"] for c in classes), "remaining": sum((c["remaining"] for c in classes), Decimal(0)),
                             "classes": classes, "unpaid": _within(report["unpaid"], q.classes)}
    return out


def unpaid(q: Question, reports: Mapping[str, Mapping[str, Any]], *, whole_school: bool, period_order: int | None) -> Answer:
    found, at, about = _by_currency(reports, q), where(q.place, whole_school), owed_for(q)
    screen = Screen("UNPAID", "Voir « Qui n’a pas payé ? »", period_order)
    if not found:
        return Answer(f"Aucun frais à payer{about}{at}.", screen=screen)
    owing: dict[str, dict[str, Any]] = {}
    for currency, part in found.items():
        for st in part["unpaid"]:
            line = owing.setdefault(str(st["enrollment_id"]), {"name": st["student_name"], "class": st["class_label"], "left": []})
            line["left"].append(money(st["remaining"], currency))
    left = " et ".join(money(p["remaining"], c) for c, p in found.items() if p["remaining"] > 0)
    n = len(owing)
    if not n:
        sentence = f"Tous les élèves concernés{at} sont en ordre{about}."
    elif q.wanted is Wanted.AMOUNT:
        sentence = f"Il reste {left} à recouvrer{about}{at}, chez {pupils(n)}."
    else:
        sentence = f"{pupils(n)}{at} {'n’est pas' if n == 1 else 'ne sont pas'} en ordre{about}. Il reste {left} à recouvrer."
    figures = [Row("Pas en ordre", value=number(n))]
    for currency, part in found.items():
        tail = f" ({_CURRENCY[currency]})" if len(found) > 1 else ""
        figures += [Row(f"En ordre{tail}", value=number(part["in_order"])), Row(f"Reste à payer{tail}", value=money(part["remaining"], currency))]
    lines = [Row(x["name"], x["class"], " + ".join(x["left"])) for x in owing.values()]
    return Answer(sentence, tuple(figures), tuple(lines[:SHOWN]), n, screen=screen)


def in_order(q: Question, reports: Mapping[str, Mapping[str, Any]], *, whole_school: bool, period_order: int | None) -> Answer:
    found, at, about = _by_currency(reports, q), where(q.place, whole_school), owed_for(q)
    screen = Screen("RECOVERY", "Voir le recouvrement", period_order)
    if not found:
        return Answer(f"Aucun frais à payer{about}{at}.", screen=screen)
    said = [f"{pupils(p['in_order'])} sur {number(p['concerned'])}{f' (frais en {_CURRENCY[c]})' if len(found) > 1 else ''}" for c, p in found.items()]
    many = any(p["in_order"] > 1 for p in found.values())
    rows = [Row(c["label"], f"{number(c['in_order'])} en ordre sur {number(c['concerned'])}", f"{_CURRENCY[cur]}" if len(found) > 1 else "") for cur, p in found.items() for c in p["classes"]]
    return Answer(f"{' et '.join(said)}{at} {'sont' if many else 'est'} en ordre{about}.", rows=tuple(rows[:SHOWN]), total_rows=len(rows), screen=screen)


def pupil_account(q: Question, matches: Sequence[Mapping[str, Any]], reports: Mapping[str, Mapping[str, Any]], *, period_order: int | None) -> Answer:
    """`matches`: the pupils who bear every word of the name, in any order."""
    name, about, screen = q.name.title(), owed_for(q), Screen("STUDENTS", "Ouvrir les élèves")
    if not matches:
        return Answer(f"Je ne trouve aucun élève « {name} » parmi ceux que vous suivez.", notes=("Vérifiez l’orthographe du nom, ou écrivez un seul de ses noms.",),
                      screen=screen, understood=False)
    lines = []
    for m in matches:
        left = [money(st["remaining"], cur) for cur, r in reports.items() for st in r["unpaid"] if str(st["enrollment_id"]) == str(m["enrollment_id"])]
        lines.append(Row(m["name"], m["class_label"] or "", " + ".join(left) or "En ordre"))
    if len(lines) > 1:
        return Answer(f"{number(len(lines))} élèves portent le nom « {name} ». Voici la situation de chacun{about}.", rows=tuple(lines[:SHOWN]), total_rows=len(lines), screen=screen)
    one, screen = lines[0], Screen("STUDENT", "Ouvrir sa fiche", student_id=str(matches[0]["student_id"]))
    owes = f"doit encore {one.value}{about}" if one.value != "En ordre" else f"est en ordre{about}"
    return Answer(f"{one.title}{f' ({one.detail})' if one.detail else ''} {owes}.", rows=(), screen=screen)


def pupil_months(pupil: Mapping[str, Any], charges: Iterable[Mapping[str, Any]], today: date) -> Answer:
    """« Combien de mois a-t-il déjà payé ? »: the charges of the pupil's own record, month by month. A month is paid when nothing of
    it is left to pay; a month begun, or free, is said apart and never counted as paid."""
    months: dict[int, list[Mapping[str, Any]]] = {}
    for c in charges:
        month = MONTHS.get((plain(str(c["fee_name"])).split() or [""])[0])
        if month:
            months.setdefault(month, []).append(c)
    screen = Screen("STUDENT", "Ouvrir sa fiche", student_id=str(pupil["student_id"]))
    who = f"{pupil['name']}{f' ({pupil["class_label"]})' if pupil['class_label'] else ''}"
    if not months:
        return Answer(f"{who} n’a aucun frais par mois cette année.", screen=screen)
    paid, begun, due, rows = [], [], [], []
    for month, parts in months.items():
        label = MONTH_LABEL[month]
        total = lambda key, only=None: [money(v, cur) for cur in ("CDF", "USD") if (v := sum((Decimal(str(p[key])) for p in parts if p["currency"] == cur), Decimal(0))) > 0]   # noqa: E731, B023
        owed, given, left = total("net_amount"), total("paid"), total("balance")
        late = any(p["due_date"] and p["due_date"] <= today and Decimal(str(p["balance"])) > 0 for p in parts)
        if not owed:
            state = "Rien à payer"
        elif not left:
            state = "Payé"
            paid.append(label)
        else:
            state = "Payé en partie" if given else "Pas payé" if late else "Pas encore dû"
            if given:
                begun.append(label)
            if late:
                due.append(label)
        rows.append(Row(label.capitalize(), state, "" if not owed else " + ".join(given) if not left else f"Reste {' + '.join(left)}"))
    said = f"{who} a payé {number(len(paid))} mois : {listed(paid)}." if paid else f"{who} n’a encore payé aucun mois en entier."
    notes = ((f"Payé en partie : {listed(begun)}.",) if begun else ()) + ((f"À payer maintenant : {listed(due)}.",) if due else ())
    return Answer(said, (Row("Mois payés", value=number(len(paid))), Row("Mois à payer maintenant", value=number(len(due)))), tuple(rows), len(rows), notes, screen)


def listed(words: Sequence[str]) -> str:
    return " et ".join(filter(None, (", ".join(words[:-1]), words[-1]))) if words else ""


def received(q: Question, amounts: Mapping[str, Any], period: Period) -> Answer:
    given = {c: Decimal(str(v or 0)) for c, v in amounts.items() if q.currency in (None, c)}
    said = " et ".join(money(v, c) for c, v in given.items() if v) or money(0, next(iter(given)))
    fee = f" pour « {q.fee.label} »" if q.fee else ""
    return Answer(f"L’école a encaissé {said}{fee} {period.said}.", notes=("Paiements reçus, moins les annulations. Les dépenses ne sont pas déduites.",), screen=Screen("CASH", "Voir la caisse"))


def spent(q: Question, amounts: Mapping[str, Any], period: Period) -> Answer:
    given = {c: Decimal(str(v or 0)) for c, v in amounts.items() if q.currency in (None, c)}
    said = " et ".join(money(v, c) for c, v in given.items() if v)
    return Answer(f"Les dépenses de caisse sont de {said} {period.said}." if said else f"Aucune dépense de caisse {period.said}.", screen=Screen("CASH", "Voir la caisse"))


# -------------------------------------------------------------------------------------------------------------- pupils
def _rows_of(q: Question, rows: Iterable[Any]) -> list[Any]:
    named = {(c.section_label, c.label) for c in q.classes}
    return [r for r in rows if not named or (r.section, r.label) in named]


def _of(gender: str | None, group: Any) -> int:
    return group.female if gender == "F" else group.male if gender == "M" else group.total


def headcount(q: Question, rows: Iterable[Any], *, whole_school: bool) -> Answer:
    kept = _rows_of(q, rows)
    n, girls, boys = (sum(_of(g, r.active) for r in kept) for g in (q.gender, "F", "M"))
    figures = () if q.gender else (Row("Filles", value=number(girls)), Row("Garçons", value=number(boys)))
    lines = [Row(r.label, r.section, number(_of(q.gender, r.active))) for r in kept]
    unknown = 0 if q.gender else n - girls - boys
    notes = (f"Le sexe n’est pas indiqué pour {pupils(unknown).lower()}.",) if unknown else ()
    return Answer(f"{pupils(n, q.gender)} {'fréquente' if n < 2 else 'fréquentent'} l’école en ce moment{where(q.place, whole_school)}.", figures,
                  tuple(lines[:SHOWN]), len(lines), notes, Screen("HEADCOUNTS", "Voir les effectifs"))


def classes(q: Question, seen: Sequence[SchoolClass], *, whole_school: bool) -> Answer:
    kept = [c for c in seen if not q.classes or c in q.classes]
    n = len(kept)
    return Answer(f"{number(n)} classe{'s' if n > 1 else ''}{where(q.place, whole_school)}.", rows=tuple(Row(c.label, c.section_label) for c in kept[:SHOWN]), total_rows=n,
                  screen=Screen("HEADCOUNTS", "Voir les effectifs"))


def departures(q: Question, rows: Iterable[Any], *, whole_school: bool) -> Answer:
    kept, gone = _rows_of(q, rows), []
    for code, one, many in (("ABANDON", "abandon", "abandons"), ("TRANSFER", "transfert", "transferts"), ("DEATH", "décès", "décès")):
        if code in q.events:
            group = {"ABANDON": "abandoned", "TRANSFER": "transferred", "DEATH": "deceased"}[code]
            n = sum(_of(q.gender, getattr(r, group)) for r in kept)
            gone.append((f"{number(n)} {many if n > 1 else one}" if n else f"aucun {one}", group))
    who = {"F": " (filles)", "M": " (garçons)"}.get(q.gender or "", "")
    said = " et ".join(x for x, _ in gone)
    lines = [Row(r.label, r.section, number(sum(_of(q.gender, getattr(r, g)) for _, g in gone))) for r in kept if any(_of(q.gender, getattr(r, g)) for _, g in gone)]
    return Answer(f"{said[:1].upper()}{said[1:]}{who} depuis le début de l’année{where(q.place, whole_school)}.", rows=tuple(lines[:SHOWN]), total_rows=len(lines),
                  screen=Screen("HEADCOUNTS", "Voir les effectifs"))


def absences(q: Question, report: Mapping[str, Any], period: Period, *, whole_school: bool) -> Answer:
    """A call that was not made is said: « 0 absent » with no call would be a false good news."""
    at, screen = where(q.place, whole_school), Screen("ATTENDANCE", "Voir les présences")
    if report.get("closed"):
        return Answer(f"Il n’y a pas classe {period.said} : {report['closed']}.", screen=screen)
    kept = _within(report["classes"], q.classes)
    said, lines = [], []
    for code, key, one, many in (("ABSENT", "absent_days", "absent", "absents"), ("LATE", "late_days", "en retard", "en retard")):
        if code in q.events:
            who = [(p, c) for c in kept for p in c["pupils"] if p[key]]
            said.append(f"{number(len(who))} {'élève' if len(who) == 1 else 'élèves'} {many if len(who) > 1 else one}" if who else f"aucun élève {one}")
            lines += [Row(p["name"], c["label"], f"{len(p[key])} jours" if len(p[key]) > 1 else ("retard" if code == "LATE" else "")) for p, c in who]
    called = sum(c["called"] for c in kept)
    missing = sum(c["missing_calls"] for c in kept)
    if not called:
        return Answer(f"Aucun appel n’a été fait {period.said}{at}. Je ne peux donc pas dire qui est absent.", screen=screen)
    notes = (f"{number(missing)} appel{'s' if missing > 1 else ''} pas encore fait{'s' if missing > 1 else ''} : le nombre peut augmenter.",) if missing else ()
    text = " et ".join(said)
    return Answer(f"{text[:1].upper()}{text[1:]} {period.said}{at}.", rows=tuple(lines[:SHOWN]), total_rows=len(lines), notes=notes, screen=screen)


def typeset(answer: Answer) -> Answer:
    """French spacing: a guillemet or a question mark never stands alone at the start of a line."""
    def fix(text: str) -> str:
        return text.replace("« ", "«\u00a0").replace(" »", "\u00a0»").replace(" ?", "\u00a0?").replace(" :", "\u00a0:")
    return replace(answer, sentence=fix(answer.sentence), notes=tuple(map(fix, answer.notes)), rows=tuple(replace(r, title=fix(r.title)) for r in answer.rows))


def with_corrections(answer: Answer, q: Question) -> Answer:
    """What was read in place of what was typed is always shown."""
    if not q.corrected:
        return answer
    return replace(answer, notes=(*answer.notes, "J’ai lu : " + ", ".join(f"« {SHOWN_AS.get(read, read)} » pour « {typed} »" for typed, read in q.corrected) + "."))


TOPIC_LABEL = {Topic.UNPAID: "les impayés", Topic.IN_ORDER: "les paiements", Topic.PUPIL_ACCOUNT: "les paiements des élèves", Topic.RECEIVED: "l’argent encaissé",
               Topic.SPENT: "les dépenses", Topic.HEADCOUNT: "les effectifs", Topic.CLASSES: "les classes", Topic.DEPARTURES: "les départs", Topic.ABSENCES: "les présences"}
