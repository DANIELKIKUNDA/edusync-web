"""The device answers as the server does from the same figures: contracts/QUESTION_ANSWERS.json holds the copies of the screens of one
school, questions, and what the server answers; frontend/tests/questions_kept.test.ts gives the same copies to the device.
After a change of a sentence: python backend/tests/test_questions_kept.py"""
from __future__ import annotations

import json
from dataclasses import asdict
from datetime import date
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

from edusync.modules.questions.application.queries import AskHandler
from edusync.modules.questions.domain.answer_people import Person
from edusync.modules.questions.domain.question import Fee, SchoolClass, Topic
from edusync.modules.questions.domain.right_names import RIGHT_NAMES

CONTRACT = Path(__file__).resolve().parents[2] / "contracts" / "QUESTION_ANSWERS.json"
EVERY = frozenset(RIGHT_NAMES)
TODAY, YEAR = date(2026, 12, 30), (date(2026, 9, 1), date(2027, 6, 30))
_C = lambda i, label, code, section: SchoolClass(i, label, code, section)                                          # noqa: E731
CLASSES = (_C("m1", "1re maternelle A", "MATERNELLE", "Maternelle"), _C("p1", "1re A", "PRIMAIRE", "Primaire"), _C("p2", "2e A", "PRIMAIRE", "Primaire"), _C("s7a", "7e A", "SECONDAIRE", "Secondaire"),
           _C("s7b", "7e B", "SECONDAIRE", "Secondaire"), SchoolClass("x1", "3e MA A", "SECONDAIRE", "Secondaire", "Mécanique Automobile", "MA"))
MONTHS = ("Septembre", "Octobre", "Novembre", "Décembre", "Janvier")
FEES = (Fee("min", "Minerval", tuple(enumerate(MONTHS, 1))), Fee("tr", "Transport", ((1, "Septembre"), (2, "Octobre"))), Fee("ins", "Inscription", ()), Fee("eta", "Frais de l’État", ((1, "1re tranche"), (2, "2e tranche"))))


def _due(*owed: tuple[str, str, str, str], concerned: int = 30, each: str = "0") -> dict:
    """owed: (enrollment, name, class, amount)."""
    label = {c.id: c.label for c in CLASSES}
    left = {c.id: [Decimal(a) for _, _, k, a in owed if k == c.id] for c in CLASSES}
    return {"classes": [{"class_id": c.id, "label": c.label, "concerned": concerned, "in_order": concerned - len(left[c.id]), "remaining": str(sum(left[c.id], Decimal(each))), "expected": str(Decimal(concerned) * 35000), "collected": str(Decimal(concerned) * 35000 - sum(left[c.id], Decimal(each)))} for c in CLASSES] if concerned else [],
            "unpaid": [{"enrollment_id": e, "student_name": n, "class_id": k, "class_label": label[k], "remaining": a} for e, n, k, a in owed]}


K, M, T = ("e1", "KABONGO Amani Ruth"), ("e2", "MWAMBA Ilunga Jean"), ("e3", "TSHALA Ngoy Esther")
NOTHING = _due(concerned=0)
DUE = {("CDF", None, None): _due((*K, "s7a", "45000.00"), (*M, "s7b", "20000.50"), (*T, "p1", "12500.00"), ("e4", "ZOLA Petit", "m1", "5000.00"), ("e5", "KASONGO Mwamba Alice", "p2", "1000000.00")),
       ("USD", None, None): _due((*K, "s7a", "15.00"), (*T, "p1", "30.00")),
       ("CDF", None, 1): _due((*K, "s7a", "20000.00")), ("USD", None, 1): NOTHING, ("CDF", None, 2): _due((*K, "s7a", "25000.00"), (*M, "s7b", "20000.50")), ("USD", None, 2): _due((*T, "p1", "30.00")),
       ("CDF", None, 3): _due(), ("USD", None, 3): NOTHING, ("CDF", None, 4): _due((*M, "s7b", "0.50")), ("USD", None, 4): NOTHING, ("CDF", None, 5): NOTHING, ("USD", None, 5): NOTHING,
       ("CDF", "min", None): _due((*K, "s7a", "25000.00")), ("USD", "min", None): NOTHING, ("CDF", "min", 1): _due((*K, "s7a", "20000.00")), ("CDF", "tr", None): _due(), ("USD", "tr", None): _due((*T, "p1", "30.00")),
       ("CDF", "eta", 1): _due((*K, "s7a", "7000.00"), (*M, "s7b", "333.33")), ("USD", "eta", 1): NOTHING}
_D = lambda day, amount, fee=None, cur="CDF": {"day": f"2026-{day}", "currency": cur, "amount": amount, **({"fee": fee} if fee else {})}     # noqa: E731
BY_FEE = [_D("09-10", "300000.00", "Minerval"), _D("10-05", "150000.00", "Minerval"), _D("10-05", "50000.00", "Transport"), _D("11-03", "100000.00", "Minerval"), _D("11-30", "999.99", "Minerval"), _D("12-02", "80000.00", "Minerval"),
          _D("12-21", "40000.00", "Transport"), _D("12-22", "15.00", "Transport", "USD"), _D("12-28", "1234567.50", "Minerval"), _D("12-29", "60000.00", "Minerval"), _D("12-30", "45000.00", "Minerval"), _D("12-30", "5.00", "Transport", "USD")]
CASH = {"from": "2026-09-01", "to": "2026-12-30", "received_by_fee": BY_FEE, "received": [{k: v for k, v in d.items() if k != "fee"} for d in BY_FEE],
        "expenses": [_D("11-12", "30000.00"), _D("12-10", "45000.00"), _D("12-29", "2500.00"), _D("12-30", "2500.00")]}
_G = lambda f, m, n=None: {"female": f, "male": m, "total": f + m if n is None else n}                             # noqa: E731
COUNTS = [{"section": c.section_label, "label": c.label, "active": a, "abandoned": b, "transferred": t, "deceased": _G(0, 0), "enrolled": {k: a[k] + b[k] + t[k] for k in a}} for c, a, b, t in
          zip(CLASSES, (_G(10, 8), _G(600, 590), _G(15, 15), _G(20, 21, 42), _G(18, 25), _G(0, 1)), (_G(0, 0), _G(1, 0), _G(0, 0), _G(1, 2), _G(0, 0), _G(0, 0)), (_G(0, 0), _G(0, 0), _G(0, 0), _G(0, 1), _G(0, 0), _G(0, 0)))]
_P = lambda name, absent=0, late=0: {"name": name, "absent_days": ["x"] * absent, "late_days": ["x"] * late}       # noqa: E731
_A = lambda called, missing, *people: {"closed": None, "classes": [{"class_id": c.id, "label": c.label, "called": called if c.id != "m1" else 0, "absent": (c.id == "s7a") * sum(len(p["absent_days"]) for p in people), "late": (c.id == "s7a") * sum(len(p["late_days"]) for p in people),
                                                                  "present": called - (c.id == "s7a") * sum(len(p["absent_days"]) for p in people) if c.id != "m1" else 0, "missing_calls": missing if c.id == "m1" else 0,       # noqa: E731
                                                                  "pupils": list(people) if c.id == "s7a" else []} for c in CLASSES]}
ABSENT = {"2026-12-30/2026-12-30": _A(30, 1, _P(K[1], 1), _P(M[1], 0, 1)), "2026-12-28/2026-12-30": _A(90, 3, _P(K[1], 2), _P(T[1], 1, 1)), "2026-12-01/2026-12-30": _A(0, 0), "2026-12-29/2026-12-29": {"closed": "Congé", "classes": []}}
_S = lambda i, last, middle, firstname, room: {"id": "st" + i, "enrollment_id": "e" + i, "last_name": last, "middle_name": middle, "first_name": firstname, "class_label": room}       # noqa: E731
PUPILS = [_S("1", "KABONGO", "Amani", "Ruth", "7e A"), _S("2", "MWAMBA", "Ilunga", "Jean", "7e B"), _S("5", "KASONGO", "Mwamba", "Alice", "2e A"), _S("6", "KASONGO", None, "Jean", "1re A")]
_L = lambda name, net, paid, due, cur="CDF": {"fee_name": name, "currency": cur, "net_amount": net, "paid": paid, "balance": str(Decimal(net) - Decimal(paid)), "due_date": due}       # noqa: E731
CHARGES = {"st1": [_L("Inscription", "5000.00", "5000.00", None), _L("Septembre", "20000.00", "0.00", "2026-09-30"), _L("Octobre", "25000.00", "5000.00", "2026-10-31"), _L("Octobre", "10.00", "0.00", "2026-10-31", "USD"),
                   _L("Novembre", "20000.00", "20000.00", "2026-11-30"), _L("Janvier", "20000.00", "0.00", "2027-01-31"), _L("Février", "0.00", "0.00", "2027-02-28")],
           "st5": [_L("Septembre", "20000.00", "20000.00", "2026-09-30"), _L("Octobre", "20000.00", "20000.00", "2026-10-31")]}
_R = lambda e, name, room, gender, born: {"enrollment_id": e, "class_id": room, "class_label": {c.id: c.label for c in CLASSES}[room], "gender": gender, "born": born, "name": name}       # noqa: E731
ROSTER = [_R("e4", "ZOLA Petit", "m1", "M", "2022-03-04"), _R("e3", "TSHALA Ngoy Esther", "p1", "F", "2020-12-31"), _R("e6", "KASONGO Jean", "p1", "M", None), _R("e5", "KASONGO Mwamba Alice", "p2", "F", "2018-12-30"),
          _R("e1", "KABONGO Amani Ruth", "s7a", "F", "2013-12-30"), _R("e7", "BANZA Kitwa", "s7a", "M", "2013-12-31"), _R("e8", "ILUNGA Rose", "s7a", "F", "2009-02-10"), _R("e2", "MWAMBA Ilunga Jean", "s7b", "M", "2014-06-15"), _R("e9", "NGOIE Paul", "x1", "M", "2007-01-01")]
STOCK = {"items": [{"label": "Craies", "unit": "boîte", "quantity": "0.000", "low_threshold": "5.000", "out_of_stock": True}, {"label": "Papier", "unit": None, "quantity": "2.500", "low_threshold": "10.000", "out_of_stock": False}], "total": 2}
STAFF = {"ALL": 42, "ENSEIGNANT": 30, "ADMINISTRATIF": 1, "OUVRIER": 0}
SETUP = [{"code": "IDENTITY", "label": "Identité", "state": "READY", "detail": ""}, {"code": "TARIFFS", "label": "Tarifs", "state": "TO_COMPLETE", "detail": "Aucun tarif"}, {"code": "CASHIER", "label": "Caissier", "state": "TO_CONFIRM", "detail": "Vérifiez"}]


class Reads:
    """The figures of the copies, in the types the database gives."""
    def today(self): return TODAY
    def sayings(self): return ()
    def year(self): return YEAR
    def year_id(self): return "y1"
    def classes(self, right): return CLASSES
    def whole_school(self, right): return True
    def fees(self): return FEES
    def setup(self): return [(i["code"], i["label"], i["state"], i["detail"]) for i in SETUP]
    def staff(self): return {None if k == "ALL" else k: v for k, v in STAFF.items()}
    def low_stock(self): return STOCK["items"], STOCK["total"]
    def charges(self, student_id): return [{**c, "due_date": date.fromisoformat(c["due_date"]) if c["due_date"] else None} for c in CHARGES[student_id]] if student_id in CHARGES else None

    def due(self, currency, fee_id, order):
        r = DUE.get((currency, fee_id, order), NOTHING)
        return {k: [{**x, **{n: Decimal(x[n]) for n in ("remaining", "expected", "collected") if n in x}} for x in r[k]] for k in r}

    def _sum(self, rows, start, end, *keys):
        out: dict = {}
        for r in rows:
            if start.isoformat() <= r["day"] <= end.isoformat():
                out[tuple(r[k] for k in keys)] = out.get(tuple(r[k] for k in keys), Decimal(0)) + Decimal(r["amount"])
        return out

    def received(self, start, end, fee):
        if fee is None:
            return {c: v for (c,), v in self._sum(CASH["received"], start, end, "currency").items()} or {"CDF": 0}
        return {"CDF": 0, **{c: v for (c, f), v in self._sum(BY_FEE, start, end, "currency", "fee").items() if f == fee}}

    def received_by_fee(self, start, end): return [{"currency": c, "fee": f, "amount": v} for (c, f), v in self._sum(BY_FEE, start, end, "currency", "fee").items()]
    def spent(self, start, end): return {c: v for (c,), v in self._sum(CASH["expenses"], start, end, "currency").items()}
    def roster(self): return tuple(Person(r["enrollment_id"], r["name"], r["class_id"], r["class_label"], r["gender"], date.fromisoformat(r["born"]) if r["born"] else None) for r in ROSTER)
    def headcounts(self): return [SimpleNamespace(**{k: SimpleNamespace(**v) if isinstance(v, dict) else v for k, v in r.items()}) for r in COUNTS]
    def headcounts_then(self, start, end): return []
    def absences(self, start, end): return ABSENT[f"{start}/{end}"]

    def pupils(self, word):
        names = [(p, " ".join(filter(None, (p["last_name"], p["middle_name"], p["first_name"])))) for p in PUPILS]
        return [{"student_id": p["id"], "enrollment_id": p["enrollment_id"], "class_label": p["class_label"], "name": n} for p, n in names if word in n.lower()]


ASKED = ("Combien d’élèves n’ont pas payé ?", "Combien d’élèves n’ont pas payé septembre ?", "qui n'a pas payé octobre", "qui n'a pas payé novembre", "qui n’a pas payé ce mois", "qui n'a pas payé mars", "Combien reste-t-il à payer ?", "Combien reste-t-il à payer en 7e",
         "qui n'a pas payé en 7e A", "qui n’a pas payé au primaire", "Quelle classe doit le plus ?", "Qui doit le plus ?", "qui n'a pas payé en dollars", "qui n'a pas payé le minerval", "qui n'a pas payé le minerval de septembre", "qui n’a pas payé le transport",
         "Combien d’élèves sont en ordre ?", "qui est en ordre pour octobre", "combien d'élèves ont payé septembre en 7e", "Combien doit Kabongo Amani", "combien de mois Kabongo Amani a payé", "combien doit Mwamba", "combien de mois Kasongo a payé", "combien doit Kasongo Alice",
         "Combien doit Mukendi Paul", "Combien doit Inconnu Personne", "combien doit Kabongo Amani pour septembre", "Combien est entré aujourd’hui ?", "combien est entré hier", "combien est entré cette semaine", "Combien est entré ce mois ?", "combien est entré le mois passé", "combien est entré la semaine passée",
         "combien est entré en octobre", "combien est entré depuis la rentrée", "combien est entré en dollars ce mois", "combien est entré en dollars en septembre", "combien est entré pour le minerval ce mois", "compare ce mois au mois passé pour l'argent entré", "combien est entré en mars",
         "Combien avons-nous dépensé aujourd’hui ?", "combien avons nous dépensé ce mois", "combien avons-nous dépensé en octobre", "dépenses du mois passé", "Combien d’élèves avons-nous ?", "Combien de filles avons-nous ?", "combien de garçons en 7e A", "combien d'élèves au primaire",
         "Quelle classe a le plus d’élèves ?", "quelle classe a le plus de filles", "combien de classes", "combien de classes au secondaire", "Combien d’abandons cette année ?", "combien d'abandons et de transferts", "combien de décès", "combien de filles ont abandonné", "Qui est absent aujourd’hui ?",
         "qui est en retard aujourd'hui", "qui est absent hier", "qui est absent cette semaine", "qui est absent ce mois", "absents et retards en 7e A", "Combien d’enseignants avons-nous ?", "combien d'agents", "combien d'ouvriers", "combien d'agents administratifs", "Quels stocks sont faibles ?",
         "Fais le point", "qu'est-ce qui reste à faire pour mon école ?", "combien d'eleve non pas paye septanbre", "Quel est le taux de recouvrement du mois de septembre ?", "taux de recouvrement", "taux de recouvrement de la 7e", "taux de recouvrement en francs",
         "Quels sont les élèves de la 7e qui ont 13 ans ?", "quels élèves ont moins de 10 ans", "combien de filles ont plus de 10 ans", "élèves de 6 à 12 ans", "élèves de 40 ans", "quel est l'âge moyen des élèves", "qui est le plus jeune en 7e", "Quels sont les élèves de la 7e A ?",
         "quelles options avons-nous ?", "combien d'élèves en mécanique auto", "combien d'élèves par option", "quel est le pourcentage de filles", "pourcentage de filles en 7e A", "quel est le taux d'abandon", "taux d'absence aujourd'hui", "taux de présence cette semaine en 7e A",
         "combien de filles n'ont pas payé septembre", "quels élèves de moins de 10 ans n'ont pas payé", "combien de garçons n'ont pas payé novembre", "combien d'élèves n'ont pas payé la première tranche des frais de l'État", "combien d'élèves n'ont pas payé la 2e tranche du minerval", "combien d'élèves n'ont pas payé la 1re tranche", "Combien d’élèves avons-nous en 9e")
TALKS = (("Combien est entré ce mois ?", "Et le mois passé ?"), ("qui n’a pas payé septembre", "et octobre ?", "et en 7e B"), ("Combien d’élèves avons-nous ?", "Et les filles ?"))


def answered(rights=EVERY) -> list[dict]:
    talks = [(t[n], t[:n]) for t in TALKS for n in range(1, len(t))]
    out = []
    for text, before in (*((a, ()) for a in ASKED), *talks):
        answer, _, goes_on = AskHandler(Reads(), rights).ask(text, before)
        said = {k: v for k, v in asdict(answer).items() if k not in ("documents", "lesson")}
        out.append({"question": text, "before": list(before), "goes_on": goes_on, "answer": said})
    return out


def copies() -> dict:
    """What the application keeps, by address (offline/school_reads.ts)."""
    def address(path, **p):
        said = "&".join(f"{k}={v}" for k, v in p.items() if v is not None)
        return f"/api/v1/{path}{'?' + said if said else ''}"
    out = {address("finance/recovery/direction-report", year_id="y1", currency=c, fee_type_id=f, period_order=o, as_of=TODAY): r for (c, f, o), r in DUE.items()}
    out |= {address("pedagogy/attendance/report", since=k.split("/")[0], until=k.split("/")[1]): v for k, v in ABSENT.items()}
    out |= {address("personnel", status="ACTIVE", category=None if k == "ALL" else k, limit=1, offset=0): {"total": v} for k, v in STAFF.items()}
    return out | {address("questions/roster"): {"items": ROSTER}, address("finance/recovery/cash-days", year_id="y1"): CASH, address("effectifs/counts", group_by="class", scope="ALL", year_id="y1"): {"items": COUNTS}, address("stewardship/stock/low-alerts", limit=30, offset=0): STOCK,
                  address("finance/reports/students/accounts", year_id="y1"): {"items": [{"student_id": k, "charges": v} for k, v in CHARGES.items()]}, address("settings/overview"): {"readiness": {"items": SETUP}}}


def written() -> str:
    pocket = AskHandler(Reads(), EVERY).pocket()
    kept = {k: v for k, v in pocket.items() if k not in ("reading", "items", "others")}                            # the words are in QUESTION_POCKET.json
    line = lambda v: json.dumps(v, ensure_ascii=False)                                                            # noqa: E731
    return '{"today": ' + line(TODAY.isoformat()) + ',\n"pocket": ' + line({**kept, "items": [], "others": []}) + ',\n"pupils": ' + line(PUPILS) + ',\n"copies": {\n' + ",\n".join(f"{line(k)}: {line(v)}" for k, v in copies().items()) \
        + '},\n"cases": [\n' + ",\n".join(map(line, answered())) + "]}\n"


def test_the_device_is_checked_against_what_the_server_answers_today():
    assert CONTRACT.read_text(encoding="utf-8") == written(), "python backend/tests/test_questions_kept.py"


def test_every_subject_is_in_the_contract():
    assert {c["answer"]["understood"] for c in answered()} == {True, False}
    screens = {c["answer"]["screen"]["key"] for c in answered() if c["answer"]["screen"]}
    assert screens == {"UNPAID", "RECOVERY", "STUDENT", "STUDENTS", "CASH", "HEADCOUNTS", "ATTENDANCE", "PERSONNEL", "STEWARDSHIP", "SETTINGS"}


def test_the_pocket_says_what_this_person_may_ask_and_holds_no_figure():
    """The cashier keeps no subject of the prefect, and nobody keeps a figure or the name of a pupil in it."""
    few = AskHandler(Reads(), frozenset({"personnel.read"})).pocket()
    assert few["figures"]["may"] == [str(Topic.STAFF)] and few["school"] == {"classes": [], "fees": []} and few["figures"]["briefing"] == []
    told = json.dumps(AskHandler(Reads(), EVERY).pocket(), ensure_ascii=False)
    assert "KABONGO" not in told and "45000" not in told


def test_a_currency_the_cash_desk_never_saw_is_zero():
    """« en dollars » in a month with francs only used to stop the server."""
    assert AskHandler(Reads(), EVERY).ask("combien est entré en dollars en septembre")[0].sentence.startswith("L’école a encaissé 0 USD")


if __name__ == "__main__":
    CONTRACT.write_text(written(), encoding="utf-8", newline="\n")
