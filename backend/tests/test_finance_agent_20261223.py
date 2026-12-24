"""Agent finance (owner, 2026-12-23): who is contacted first, who is left alone, and what each person has to do today."""
from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from uuid import uuid4

import pytest

from edusync.modules.finance_agent.application.commands import RecordAnswer, RecordAnswerHandler
from edusync.modules.finance_agent.application.queries import AgentQueries
from edusync.modules.finance_agent.domain import today as day
from edusync.modules.finance_agent.domain.families import Answer, Plan, sort_out
from edusync.modules.finance_agent.domain.letter import School

TODAY = date(2026, 12, 23)
MONTHS = {1: "Septembre", 2: "Octobre", 3: "Novembre"}


def fee(family="F1", pupil="E1", order=3, net=100, paid=0, **more):
    return {"charge_id": f"{pupil}-{order}", "enrollment_id": pupil, "student_id": "S" + pupil, "family_id": family, "family_name": "Famille " + family,
            "student_name": "Élève " + pupil, "class_id": "C1", "class_label": "6e A", "contact_name": "", "contact_phone": "", "currency": "CDF",
            "periodicity": "MONTHLY", "period_order": order, "period_label": MONTHS.get(order, ""), "fee_label": "Minerval", "net": net, "paid": paid,
            "advance": 0, "outside": 0, **more}


def lists(rows, **known):
    facts = {"answers": {}, "last_paid": {}, "plans": {}, "visits": {}, "covered": set(), "elsewhere": set(), "today": TODAY, **known}
    return sort_out(rows, **facts)


def test_one_line_per_family_with_every_child_and_the_months():
    out = lists([fee(pupil="E1", order=2), fee(pupil="E1", order=3, paid=40), fee(pupil="E2", order=3), fee("F2", "E3", 3, paid=100)])
    assert [f["family_id"] for f in out["call"]] == ["F1"]                                        # F2 owes nothing
    f = out["call"][0]
    assert len(f["children"]) == 2 and Decimal(f["amounts"][0]["remaining"]) == 260 and f["reasons"] == ["2 mois en retard : Octobre, Novembre"]


def test_broken_promise_first_then_the_months_then_the_amount():
    rows = [fee("LONG", "A", o) for o in (1, 2, 3)] + [fee("PROMIS", "B", 3, 10), fee("GROS", "C", 3, 900), fee("PETIT", "D", 3, 50)]
    out = lists(rows, answers={"PROMIS": Answer("PROMISE", date(2026, 12, 10), date(2026, 12, 20))})
    assert [f["family_id"] for f in out["call"]] == ["PROMIS", "LONG", "GROS", "PETIT"]
    assert out["call"][0]["promise_broken"] and "devait payer le 20/12" in out["call"][0]["reasons"][0]


@pytest.mark.parametrize("answer,where", [(Answer("PROMISE", date(2026, 12, 20), TODAY), "waiting"), (Answer("PROMISE", date(2026, 12, 20), date(2026, 12, 22)), "call"),
                                          (Answer("UNREACHABLE", TODAY), "tried"), (Answer("UNREACHABLE", date(2026, 12, 22)), "call"),
                                          (Answer("DISPUTE", date(2026, 12, 1), None, "dit avoir payé"), "dispute")])
def test_the_answer_decides_the_list(answer, where):
    assert [k for k, v in lists([fee()], answers={"F1": answer}).items() if v] == [where]


def test_a_family_that_paid_after_its_promise_is_never_said_to_have_broken_it():
    promise = {"F1": Answer("PROMISE", date(2026, 12, 10), date(2026, 12, 20))}
    # the brother was paid in full: the family came, even if this child still owes
    out = lists([fee(pupil="E1"), fee(pupil="E2", paid=100)], answers=promise, last_paid={"E2": date(2026, 12, 19)})
    assert not out["call"][0]["promise_broken"] and "payé une partie" in out["call"][0]["reasons"][0]
    assert lists([fee()], answers=promise, last_paid={"E1": date(2026, 12, 9)})["call"][0]["promise_broken"]


def test_put_off_paid_by_salary_or_following_a_plan_are_left_alone():
    rows = [fee(), fee(order=0, periodicity="ONE_TIME", fee_label="Inscription", period_label="Inscription")]
    assert not lists(rows, covered={"E1-3", "E1-0"})["call"] and not lists(rows, elsewhere={"SE1"})["call"]
    plan = {"E1": Plan(Decimal(50), "CDF", None, date(2026, 9, 1))}
    kept = lists(rows, plans=plan, visits={"E1": [{"date": "2026-11-03", "amount": "50", "currency": "CDF"}]})["call"]
    assert kept[0]["reasons"] == ["Non réglé : Inscription"]     # a plan covers the months, not the enrollment
    late = lists(rows, plans=plan, visits={"E1": [{"date": "2026-10-03", "amount": "50", "currency": "CDF"}]})["call"][0]["reasons"]
    assert "Plan de paiement non suivi" in late and "1 mois en retard : Novembre" in late
    assert Plan(Decimal(50), "CDF", None, date(2026, 12, 2)).followed([], TODAY)                    # made this month: it has its chance
    assert not Plan(Decimal(50), "CDF", date(2026, 11, 1), date(2026, 12, 2)).followed([], TODAY)   # its last month is over


@pytest.mark.parametrize("args,words", [(("PROMISE", TODAY, None, None), "date promise"), (("PROMISE", TODAY, date(2026, 12, 22), None), "aujourd’hui ou plus tard"),
                                        (("PROMISE", TODAY, date(2027, 12, 1), None), "plan de paiement"), (("DISPUTE", TODAY, None, "  "), "conteste"),
                                        (("UNREACHABLE", TODAY, TODAY, None), "promesse")])
def test_an_answer_that_means_nothing_is_refused(args, words):
    with pytest.raises(ValueError, match=words):
        Answer.of(*args)


def test_a_class_is_named_only_when_it_falls_more_than_the_school():
    def room(cls, late_before, late_last):
        return [fee(pupil=f"{cls}{i}", family=f"{cls}{i}", order=o, class_id=cls, class_label=cls, paid=0 if i < late else 100)
                for o, late in ((2, late_before), (3, late_last)) for i in range(10)]
    assert day.falling_classes(room("A", 2, 6) + room("B", 2, 6)) == []                              # the whole school pays November late
    found = day.falling_classes(room("A", 1, 8) + room("B", 1, 2) + room("C", 1, 2))
    assert [(c["class_label"], c["was"], c["now"]) for c in found] == [("A", 90, 20)] and "20 % des élèves en ordre pour Novembre" in day.classes(found).text


def test_five_things_at_the_most_the_urgent_first():
    tasks = [day.reversals(1), day.receipts(2, 0), day.disputes([{}]), day.other_desks(["Ana"]), day.families([{"promise_broken": True, "contact_name": "", "family_name": "Ilunga"}]),
             day.my_desk(date(2026, 12, 22), TODAY, 8), None]
    assert [t.code for t in day.choose(tasks)] == ["DESKS_LATE", "MY_DESK_LATE", "DISPUTES", "FAMILIES", "REVERSALS"]
    assert day.my_desk(TODAY, TODAY, 9) is None and day.my_desk(TODAY, TODAY, 16).tone == "info" and day.receipts(0, 0) is None


class Facts:
    asked: list[str]
    def __init__(self): self.asked = []
    def __getattr__(self, name):
        def read(*_):
            self.asked.append(name)
            return {"year": {"id": uuid4()}, "fees_due": [fee()], "answers": {}, "last_payments": {}, "plans": {}, "covered_fees": set(), "pupils_paid_by_salary": set(),
                    "my_open_desk": date(2026, 12, 22), "desks_left_open": ["Ana"], "receipts_waiting": (1, 0), "reversals_since": 1}[name]
        return read


@pytest.mark.parametrize("rights,codes", [
    (set(), set()),
    ({"finance.cash.close", "finance.receipts.print", "finance.recovery.tab.unpaid", "finance.recovery.contacts.record"}, {"MY_DESK_LATE", "RECEIPTS", "FAMILIES"}),
    ({"finance.cash.other.read", "finance.recovery.tab.unpaid"}, {"DESKS_LATE", "REVERSALS"})])
def test_each_person_reads_only_what_his_rights_open(rights, codes):
    facts = Facts()
    out = AgentQueries(facts, frozenset(rights), uuid4()).today(datetime(2026, 12, 23, 9))
    assert {t["code"] for t in out["tasks"]} == codes and (rights or not facts.asked)


def test_a_family_outside_the_scope_is_refused_and_nothing_is_kept():
    class Answers:
        kept = 0
        def follows(self, *_): return False
        def keep(self, *_): self.kept += 1
    answers = Answers()
    with pytest.raises(LookupError):
        RecordAnswerHandler(Facts(), answers, None)(RecordAnswer(uuid4(), "UNREACHABLE", None, None, datetime(2026, 12, 23, 9)))
    assert not answers.kept


def letter_of(rows, now=datetime(2026, 12, 23, 9), rights=("finance.recovery.contacts.record",), **known):
    class One(Facts):
        def __getattr__(self, name):
            if name == "school":
                return lambda: School("Complexe Scolaire Les Amis", "Lubumbashi", "0990 000 001")
            if name in known or name in ("fees_due", "year"):
                return lambda *_: {"fees_due": rows, "year": {"id": uuid4(), "label": "2026-2027"}, **known}[name]
            return super().__getattr__(name)
    out = AgentQueries(One(), frozenset(rights), uuid4()).families(now)
    return next(f for name in ("call", "tried", "dispute", "waiting") for f in out[name])


def test_the_letter_names_the_school_the_children_and_what_remains():
    f = letter_of([fee(pupil="E1", order=2), fee(pupil="E1", order=3), fee(pupil="E2", order=3, net=45000)])
    text = f["message"]["letter"]
    assert text.startswith("COMPLEXE SCOLAIRE LES AMIS\n\nLubumbashi, le 23 décembre 2026\n\nObjet : Rappel des frais scolaires, année scolaire 2026-2027")
    assert "Madame, Monsieur," in text and "• Élève E1 (6e A) : octobre et novembre, soit 200 FC" in text and "Total : 45 200 FC" in text
    assert "Si vous avez déjà payé" in text and text.endswith("La Direction\nComplexe Scolaire Les Amis\nTél. : 0990 000 001")
    sms = f["message"]["sms"]
    assert sms.startswith("COMPLEXE SCOLAIRE LES AMIS : Madame, Monsieur, sauf erreur") and "45 200 FC" in sms and "\n" not in sms
    assert not set(sms) & set("’çêô•\u202f\u00a0") and len(sms) <= 459                             # three SMS at the most


def test_the_letter_follows_the_answer_of_the_family():
    broken = letter_of([fee()], answers={"F1": Answer("PROMISE", date(2026, 12, 10), date(2026, 12, 20))})["message"]
    assert "un paiement pour le 20 décembre 2026. Sauf erreur" in broken["letter"] and "20 décembre 2026. Sauf erreur" in broken["sms"]
    dispute = letter_of([fee()], answers={"F1": Answer("DISPUTE", date(2026, 12, 10), None, "dit avoir payé, propos privés")})["message"]
    assert "vérifiions ensemble" in dispute["letter"] and "Rappel" not in dispute["letter"] and "propos privés" not in dispute["letter"] + dispute["sms"]
    assert "message" not in letter_of([fee()], answers={"F1": Answer("PROMISE", TODAY, date(2026, 12, 30))})        # it keeps its word: no letter
    assert "message" not in letter_of([fee()], rights=())                                                          # reads only: writes to nobody
