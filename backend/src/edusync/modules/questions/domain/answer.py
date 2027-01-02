"""The answer to a question: one sentence, its figures, the names, and the screen that shows the same thing."""
from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date
from decimal import Decimal
from typing import Any

from edusync.modules.questions.domain.analysis import change, shares, where_to_begin
from edusync.modules.questions.domain.period import Period
from edusync.modules.questions.domain.question import Question, SchoolClass, Topic, Wanted
from edusync.modules.questions.domain.vocabulary import MONTH_LABEL, MONTHS, SHOWN_AS
from edusync.modules.questions.domain.words import plain

SHOWN = 30                                       # names given with the answer; the screen has them all
CURRENCY_SAID = {"CDF": "FC", "USD": "USD"}
TRANCHE_SAID = {1: "1re tranche", 2: "2e tranche", 3: "3e tranche", 4: "4e tranche"}


@dataclass(frozen=True, slots=True)
class Row:
    title: str
    detail: str = ""
    value: str = ""
    share: int | None = None                     # its part of the whole, in percent


@dataclass(frozen=True, slots=True)
class Screen:
    """Where the same figure is shown. The application of the school opens it, with the right of the person."""
    key: str                                     # UNPAID | CASH | HEADCOUNTS | ATTENDANCE | STUDENTS | CHECKOUT…
    label: str
    period_order: int | None = None
    student_id: str | None = None
    section: str | None = None                   # the part of the settings


@dataclass(frozen=True, slots=True)
class Document:
    """The same list, to keep or print."""
    key: str                                     # UNPAID_PDF
    label: str
    currency: str
    fee_id: str | None = None
    period_order: int | None = None


@dataclass(frozen=True, slots=True)
class Answer:
    sentence: str
    figures: tuple[Row, ...] = ()
    rows: tuple[Row, ...] = ()
    total_rows: int = 0
    notes: tuple[str, ...] = ()
    screen: Screen | None = None
    understood: bool = True
    lesson: bool = False                         # its lines are steps that can be shown on the real screen
    documents: tuple[Document, ...] = ()


# ------------------------------------------------------------------------------------------------------------- wording
def number(n: int) -> str:
    return f"{n:,}".replace(",", " ")


def money(amount: Any, currency: str) -> str:
    v = Decimal(str(amount or 0)).quantize(Decimal("0.01"))
    whole, cents = f"{v:,.2f}".replace(",", " ").split(".")
    return f"{whole}{'' if cents == '00' else ',' + cents} {CURRENCY_SAID[currency]}"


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
        part = f", {TRANCHE_SAID[q.tranche]}" if q.tranche else ""
        return f" pour « {q.fee.label} »{of}{part}"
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
    if q.rank == "CLASS" and n:
        return _classes_that_owe(found, about, at, screen)
    if not n:
        sentence = f"Tous les élèves concernés{at} sont en ordre{about}."
    elif q.wanted is Wanted.AMOUNT:
        sentence = f"Il reste {left} à recouvrer{about}{at}, chez {pupils(n)}."
    else:
        sentence = f"{pupils(n)}{at} {'n’est pas' if n == 1 else 'ne sont pas'} en ordre{about}. Il reste {left} à recouvrer."
    figures = [Row("Pas en ordre", value=number(n))]
    for currency, part in found.items():
        tail = f" ({CURRENCY_SAID[currency]})" if len(found) > 1 else ""
        figures += [Row(f"En ordre{tail}", value=number(part["in_order"])), Row(f"Reste à payer{tail}", value=money(part["remaining"], currency))]
    lines = [Row(x["name"], x["class"], " + ".join(x["left"])) for x in owing.values()]
    if q.rank == "PUPIL" and n:
        # one currency at a time: francs and dollars are never added, so never ranked together
        most = [(cur, max(p["unpaid"], key=lambda st: st["remaining"])) for cur, p in found.items() if p["unpaid"]]
        sentence = "Doit le plus : " + " ; ".join(f"{st['student_name']} ({st['class_label']}), {money(st['remaining'], cur)}" for cur, st in most) + "."
        lines = [Row(st["student_name"], st["class_label"], money(st["remaining"], cur)) for cur, p in found.items() for st in sorted(p["unpaid"], key=lambda st: -st["remaining"])]
        return Answer(sentence, rows=tuple(lines), total_rows=len(lines), screen=screen)
    notes = []
    for currency, part in found.items():
        if len(q.classes) != 1 and (first := where_to_begin(part["classes"])):
            names, share = first
            notes.append(f"Par où commencer{f' ({CURRENCY_SAID[currency]})' if len(found) > 1 else ''} : {listed(names)} {'doit' if len(names) == 1 else 'doivent ensemble'} {share} % du reste.")
    return Answer(sentence, tuple(figures), tuple(lines), n, tuple(notes), screen=screen)


def _classes_that_owe(found: Mapping[str, Mapping[str, Any]], about: str, at: str, screen: Screen) -> Answer:
    said, rows = [], []
    for currency, part in found.items():
        ranked = shares((c["label"], c["remaining"]) for c in part["classes"])
        behind = {c["label"]: c["concerned"] - c["in_order"] for c in part["classes"]}
        if ranked:
            label, left, share = ranked[0]
            said.append(f"{label} : {money(left, currency)}, soit {share} % du reste")
        rows += [Row(label, f"{pupils(behind[label])} · {share} %", money(left, currency), share) for label, left, share in ranked]
    return Answer(f"La classe qui doit le plus{about}{at} est {' ; '.join(said)}.", rows=tuple(rows), total_rows=len(rows), screen=screen)


def in_order(q: Question, reports: Mapping[str, Mapping[str, Any]], *, whole_school: bool, period_order: int | None) -> Answer:
    found, at, about = _by_currency(reports, q), where(q.place, whole_school), owed_for(q)
    screen = Screen("RECOVERY", "Voir le recouvrement", period_order)
    if not found:
        return Answer(f"Aucun frais à payer{about}{at}.", screen=screen)
    said = [f"{pupils(p['in_order'])} sur {number(p['concerned'])}{f' (frais en {CURRENCY_SAID[c]})' if len(found) > 1 else ''}" for c, p in found.items()]
    many = any(p["in_order"] > 1 for p in found.values())
    rows = [Row(c["label"], f"{number(c['in_order'])} en ordre sur {number(c['concerned'])}", f"{CURRENCY_SAID[cur]}" if len(found) > 1 else "") for cur, p in found.items() for c in p["classes"]]
    return Answer(f"{' et '.join(said)}{at} {'sont' if many else 'est'} en ordre{about}.", rows=tuple(rows), total_rows=len(rows), screen=screen)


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
        return Answer(f"{number(len(lines))} élèves portent le nom « {name} ». Voici la situation de chacun{about}.", rows=tuple(lines), total_rows=len(lines), screen=screen)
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


def compared(now: Mapping[str, Decimal], then: Mapping[str, Any] | None, period: Period, past: Period | None) -> str:
    """« C’est 20 % de plus qu’en novembre, aux mêmes dates (40 000 FC). » A day is not said in percent: one day is too short."""
    if past is None or then is None:
        return ""
    said = []
    for currency in dict.fromkeys((*now, *then)):
        old, new_ = Decimal(str(then.get(currency) or 0)), now.get(currency, Decimal(0))
        if not old and not new_:
            continue
        moved = change(new_, old)
        if past.start == past.end or moved is None:
            said.append(f"{past.said[:1].upper()}{past.said[1:]} : {money(old, currency)}.")
        elif moved[0] == "SAME":
            said.append(f"C’est autant que {past.said} ({money(old, currency)}).")
        else:
            than = f"qu’{past.said}" if past.said[0] in "ae" else f"que {past.said}"
            said.append(f"C’est {moved[1]} % de {'plus' if moved[0] == 'MORE' else 'moins'} {than} ({money(old, currency)}).")
    return " " + " ".join(said) if said else ""


def received(q: Question, amounts: Mapping[str, Any], period: Period, *, then: Mapping[str, Any] | None = None, past: Period | None = None,
             by_fee: Iterable[Mapping[str, Any]] = ()) -> Answer:
    given = {c: Decimal(str(v or 0)) for c, v in amounts.items() if q.currency in (None, c)}
    said = " et ".join(money(v, c) for c, v in given.items() if v) or money(0, next(iter(given), q.currency or "CDF"))
    fee = f" pour « {q.fee.label} »" if q.fee else ""
    lines = list(by_fee)
    rows = [Row(name, f"{share} %{f' des {CURRENCY_SAID[c]}' if len(given) > 1 else ''}", money(v, c), share) for c in given
            for name, v, share in shares((x["fee"], Decimal(str(x["amount"]))) for x in lines if x["currency"] == c)]
    return Answer(f"L’école a encaissé {said}{fee} {period.said}.{compared(given, then, period, past)}", rows=tuple(rows), total_rows=len(rows), notes=("Paiements reçus, moins les annulations. Les dépenses ne sont pas déduites.",), screen=Screen("CASH", "Voir la caisse"))


def spent(q: Question, amounts: Mapping[str, Any], period: Period, *, then: Mapping[str, Any] | None = None, past: Period | None = None) -> Answer:
    given = {c: Decimal(str(v or 0)) for c, v in amounts.items() if q.currency in (None, c)}
    said = " et ".join(money(v, c) for c, v in given.items() if v)
    text = f"Les dépenses de caisse sont de {said} {period.said}." if said else f"Aucune dépense de caisse {period.said}."
    return Answer(text + compared(given, then, period, past), screen=Screen("CASH", "Voir la caisse"))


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
    if q.rank == "CLASS" and lines:
        kept = sorted(kept, key=lambda r: -_of(q.gender, r.active))
        lines = [Row(r.label, r.section, number(_of(q.gender, r.active))) for r in kept]
        return Answer(f"{lines[0].title} est la classe qui a le plus de {'filles' if q.gender == 'F' else 'garçons' if q.gender == 'M' else 'monde'} : {pupils(_of(q.gender, kept[0].active), q.gender)}.",
                      rows=tuple(lines), total_rows=len(lines), screen=Screen("HEADCOUNTS", "Voir les effectifs"))
    unknown = 0 if q.gender else n - girls - boys
    notes = (f"Le sexe n’est pas indiqué pour {pupils(unknown).lower()}.",) if unknown else ()
    return Answer(f"{pupils(n, q.gender)} {'fréquente' if n < 2 else 'fréquentent'} l’école en ce moment{where(q.place, whole_school)}.", figures,
                  tuple(lines), len(lines), notes, Screen("HEADCOUNTS", "Voir les effectifs"))


def headcount_then(q: Question, rows: Iterable[Mapping[str, Any]], period: Period, *, whole_school: bool) -> Answer:
    """Who was enrolled between two days, or who was at the school at the end of them: from the dates written in the records."""
    ids = {c.id for c in q.classes}
    kept = [r for r in rows if not ids or str(r["class_id"]) in ids]
    new_ones = q.topic is Topic.ENROLLED
    of = lambda r, g: r[("joined" if new_ones else "there") + {"F": "_f", "M": "_m"}.get(g or "", "")]        # noqa: E731
    n = sum(of(r, q.gender) for r in kept)
    figures = () if q.gender else (Row("Filles", value=number(sum(of(r, "F") for r in kept))), Row("Garçons", value=number(sum(of(r, "M") for r in kept))))
    lines = [Row(r["label"], r["section"], number(of(r, q.gender))) for r in kept if of(r, q.gender)]
    e, s = ("e" if q.gender == "F" else ""), ("s" if n > 1 else "")
    text = f"{pupils(n, q.gender)} inscrit{e}{s} {period.said}{where(q.place, whole_school)}." if new_ones else \
        f"{pupils(n, q.gender)} {'fréquentait' if n < 2 else 'fréquentaient'} l’école le {period.end:%d/%m/%Y}{where(q.place, whole_school)}."
    return Answer(text, figures, tuple(lines), len(lines), ("Compté avec la date d’inscription écrite dans chaque dossier.",), Screen("HEADCOUNTS", "Voir les effectifs"))


def classes(q: Question, seen: Sequence[SchoolClass], *, whole_school: bool) -> Answer:
    kept = [c for c in seen if not q.classes or c in q.classes]
    n = len(kept)
    return Answer(f"{number(n)} classe{'s' if n > 1 else ''}{where(q.place, whole_school)}.", rows=tuple(Row(c.label, c.section_label) for c in kept), total_rows=n,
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
    return Answer(f"{said[:1].upper()}{said[1:]}{who} depuis le début de l’année{where(q.place, whole_school)}.", rows=tuple(lines), total_rows=len(lines),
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
    return Answer(f"{text[:1].upper()}{text[1:]} {period.said}{at}.", rows=tuple(lines), total_rows=len(lines), notes=notes, screen=screen)


# ------------------------------------------------------------------------------------------------------ staff, stock, all
def staff(q: Question, counts: Mapping[str | None, int], *, whole_school: bool) -> Answer:
    n = counts[q.staff]
    one, many = {"ENSEIGNANT": ("enseignant", "enseignants"), "ADMINISTRATIF": ("agent administratif", "agents administratifs"), "OUVRIER": ("ouvrier", "ouvriers")}.get(q.staff or "", ("agent", "agents"))
    figures = () if q.staff else tuple(Row(label, value=number(counts[k])) for k, label in (("ENSEIGNANT", "Enseignants"), ("ADMINISTRATIF", "Administratifs"), ("OUVRIER", "Ouvriers")))
    return Answer(f"{number(n) if n else 'Aucun'} {many if n > 1 else one} en service{'' if whole_school else ' parmi ceux que vous suivez'}.", figures, screen=Screen("PERSONNEL", "Voir le personnel"))


def stock(items: Sequence[Mapping[str, Any]], total: int) -> Answer:
    screen = Screen("STEWARDSHIP", "Ouvrir l’intendance")
    if not total:
        return Answer("Aucun article n’est sous son seuil d’alerte.", screen=screen)
    amount = lambda v: f"{Decimal(str(v)).normalize():f}".replace(".", ",")                                    # noqa: E731
    out = sum(1 for i in items if i["out_of_stock"])
    rows = tuple(Row(i["label"], "Épuisé" if i["out_of_stock"] else f"Seuil d’alerte : {amount(i['low_threshold'])}", f"{amount(i['quantity'])} {i['unit'] or ''}".strip()) for i in items)
    return Answer(f"{number(total)} article{'s' if total > 1 else ''} à réapprovisionner{f', dont {out} épuisé' + ('s' if out > 1 else '') if out else ''}.", rows=rows, total_rows=total, screen=screen)


BRIEFING_TITLE = {Topic.RECEIVED: "Argent encaissé", Topic.SPENT: "Dépenses", Topic.UNPAID: "Reste à recouvrer", Topic.ABSENCES: "Présences", Topic.DEPARTURES: "Départs", Topic.STOCK: "Stocks"}


def briefing(parts: Sequence[tuple[Topic, Answer]], today: date) -> Answer:
    """The point of the day: each line is the answer to its own question, word for word."""
    rows = tuple(Row(BRIEFING_TITLE[topic], a.sentence) for topic, a in parts)
    begin = tuple(n for topic, a in parts if topic is Topic.UNPAID for n in a.notes)
    return Answer(f"Voici le point au {today:%d/%m/%Y}.", rows=rows, total_rows=len(rows), notes=begin)


def cut(answer: Answer) -> Answer:
    """The first lines only, on a screen: `total_rows` says how many there are."""
    return replace(answer, rows=answer.rows[:SHOWN])


def typeset(answer: Answer) -> Answer:
    """French spacing: a guillemet or a question mark never stands alone at the start of a line."""
    def fix(text: str) -> str:
        for loose, tied in (("« ", "«\u00a0"), (" »", "\u00a0»"), (" ?", "\u00a0?"), (" :", "\u00a0:"), (" ;", "\u00a0;"), (" %", "\u00a0%")):
            text = text.replace(loose, tied)
        return text
    return replace(answer, sentence=fix(answer.sentence), notes=tuple(map(fix, answer.notes)), rows=tuple(replace(r, title=fix(r.title), detail=fix(r.detail)) for r in answer.rows))


def with_corrections(answer: Answer, q: Question) -> Answer:
    """What was read in place of what was typed is always shown."""
    if not q.corrected:
        return answer
    return replace(answer, notes=(*answer.notes, "J’ai lu : " + ", ".join(f"« {SHOWN_AS.get(read, read)} » pour « {typed} »" for typed, read in q.corrected) + "."))


TOPIC_LABEL = {Topic.UNPAID: "les impayés", Topic.IN_ORDER: "les paiements", Topic.RECOVERY: "le recouvrement", Topic.OPTIONS: "les options", Topic.PUPIL_ACCOUNT: "les paiements des élèves", Topic.RECEIVED: "l’argent encaissé",
               Topic.SPENT: "les dépenses", Topic.HEADCOUNT: "les effectifs", Topic.ENROLLED: "les inscriptions", Topic.CLASSES: "les classes", Topic.DEPARTURES: "les départs", Topic.ABSENCES: "les présences",
               Topic.STAFF: "le personnel", Topic.STOCK: "les stocks", Topic.BRIEFING: "les chiffres de l’école", Topic.SETUP: "les paramètres de l’école"}
