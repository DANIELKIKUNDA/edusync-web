"""The money of an organisation and the entry in a school (part 3, 2026-12-27): sums, alert, who sees what. No database here."""
from __future__ import annotations

from contextlib import contextmanager
from datetime import date
from decimal import Decimal as D
from io import BytesIO
from uuid import uuid4

import pytest
from pypdf import PdfReader

from edusync.adapters.documents.organisation_money import money_pdf
from edusync.adapters.organisation_money_read_model import PostgresSchoolAccounts
from edusync.modules.organisations.application.money import MoneyQueries
from edusync.modules.organisations.application.pupils import PupilQueries
from edusync.modules.organisations.domain.figures import UNREADABLE, Heading
from edusync.modules.organisations.domain.members import OBSERVER, RESPONSIBLE, OrganisationActor
from edusync.modules.organisations.domain.money import ClassMoney, Fees, MoneySynthesis, Received, SchoolMoney, is_due
from edusync.modules.organisations.domain.organisation import COORDINATION, PRIVATE, PUBLIC
from edusync.modules.organisations.domain.policy import Policy
from edusync.modules.organisations.domain.pupils import Guardian, Pupil
from edusync.modules.parents.domain.money import Charge
from edusync.modules.school_modules.domain.catalog import FINANCE, PEDAGOGY
from edusync.modules.subscriptions.domain.billing import invoice_total, settle_by_hand
from edusync.shared.application.errors import NotFound
from edusync.shared.domain.errors import RuleViolation

TODAY = date(2026, 12, 27)
PRIMARY, NURSERY = Heading("PRIMAIRE", "Primaire", 20), Heading("MATERNELLE", "Maternelle", 10)
ALL, NO_MONEY = (FINANCE, PEDAGOGY), (PEDAGOGY,)


def fees(cur, due, paid, later=0): return Fees(cur, D(due) + D(later), D(paid), D(due), D(min(due, paid)))
def room(label, section, *held): return ClassMoney(uuid4(), label, section, held)
def school(name, *rooms, came=()): return SchoolMoney.read(uuid4(), name, "2026-2027", rooms, came)


GOOD = school("Bonne", room("1re", PRIMARY, fees("CDF", 100, 90, 200)), room("M1", NURSERY, fees("CDF", 100, 80), fees("USD", 10, 10)), came=[Received("CDF", D(5), D(15), D(40), D(170))])
SLOW = school("Lente", room("1re", PRIMARY, fees("CDF", 200, 80)), came=[Received("CDF", D(1), D(2), D(3), D(80)), Received("USD", D(0), D(0), D(4), D(4))])


# ---------------------------------------------------------------------------------------------------------------- the rules
@pytest.mark.parametrize(("monthly", "day", "due"), [(True, date(2026, 12, 1), False), (True, date(2026, 11, 30), True), (True, None, False), (True, date(2027, 1, 5), False),
                                                     (False, date(2026, 12, 27), True), (False, date(2026, 12, 28), False), (False, None, True)])
def test_a_school_month_is_due_once_it_is_over(monthly, day, due):
    assert is_due(monthly=monthly, due_date=day, today=TODAY) is due


def test_francs_and_dollars_are_never_added():
    with pytest.raises(ValueError):
        _ = fees("CDF", 1, 1) + fees("USD", 1, 1)
    t = MoneySynthesis((GOOD, SLOW)).total
    assert [(f.currency, f.due, f.due_settled, f.late, f.left) for f in t.fees] == [("CDF", D(400), D(250), D(150), D(350)), ("USD", D(10), D(10), D(0), D(0))]
    assert [(r.currency, r.today, r.year) for r in t.received] == [("CDF", D(6), D(250)), ("USD", D(0), D(4))]


def test_the_excess_of_one_does_not_hide_the_delay_of_another():
    both = Fees.of("CDF", D(100), D(150), D(100), due=True) + Fees.of("CDF", D(100), D(50), D(50), due=True)
    assert (both.late, both.rate) == (D(50), D("75.0"))


def test_nothing_due_yet_is_not_a_bad_payer():
    new = school("Neuve", room("1re", PRIMARY, fees("CDF", 0, 0, 500)))
    lines = MoneySynthesis((new, GOOD, SLOW)).by_school()
    assert [x.label for x in lines] == ["Lente", "Bonne", "Neuve"] and lines[2].worst_rate is None


def test_sections_and_schools_give_the_same_total():
    s = MoneySynthesis((GOOD, SLOW))
    for lines in (s.by_section(), s.by_school(), s.by_class()):
        assert sum((f.due for x in lines for f in x.fees if f.currency == "CDF"), D(0)) == D(400)
    assert [x.label for x in s.by_section()] == ["Maternelle", "Primaire"]


# ------------------------------------------------------------------------------------------------------------- who sees what
class World:
    """Portfolio, accounts, doors and pupils, in memory."""
    def __init__(self, *held, modules=ALL):
        self.held, self.modules, self.asked, self.pupils = {s.id: s for s in held}, dict.fromkeys((s.id for s in held), modules), [], []
    def _row(self, s): return {"id": s.id, "code": "E", "name": s.name, "city": None, "province": None, "modules": self.modules[s.id]}
    def schools(self, organisation_id, q=None): return [self._row(s) for s in self.held.values()]
    def school(self, organisation_id, school_id): return self._row(self.held[school_id]) if school_id in self.held else None
    def of(self, schools): self.asked += [s["id"] for s in schools]; return [self.held[s["id"]] for s in schools]
    @contextmanager
    def enter(self, school_id): self.asked.append(school_id); yield self
    def of_class(self, class_id): return [p for p in self.pupils if p.class_id == class_id]
    def named(self, words, limit): return [p for p in self.pupils if words.lower() in p.name.lower()][:limit]
    def one(self, student_id): return next((p for p in self.pupils if p.id == student_id), None)
    def guardians(self, student_id): return [Guardian("Maman Test", "Mère", "0990000000", True)]
    def file(self, pupil): return self
    def charges(self): return [Charge("Octobre", "CDF", D(50), D(20), date(2026, 10, 1))]
    def payments(self): return [{"receipt": "R1"}]
    def proclaimed(self): return []
    def missed(self): return []
    def days_called(self): return 12


def actor(kind=PRIVATE, role=RESPONSIBLE, **policy):
    model = Policy.model(kind)
    return OrganisationActor(uuid4(), uuid4(), "ORG-1", "Groupe Espoir", role, Policy(kind, frozenset(policy.pop("sees", model.chosen)), **policy))


def money(world, who=None): return MoneyQueries(world, world, who or actor())
def pupils(world, who=None): return PupilQueries(world, world, who or actor(), TODAY)


@pytest.mark.parametrize("kind", [COORDINATION, PUBLIC])
def test_the_money_is_closed_to_a_coordination_even_if_it_was_recorded(kind):
    world = World(GOOD)
    for ask in (lambda q: q.whole(), lambda q: q.school(GOOD.id)):
        with pytest.raises(RuleViolation) as refused:
            ask(money(world, actor(kind, sees={"HEADCOUNTS", "MONEY"})))
        assert refused.value.status == 403
    assert world.asked == []


def test_the_alert_is_the_one_of_the_organisation():
    assert [x["label"] for x in money(World(GOOD, SLOW)).whole()["by_school"] if x["alarming"]] == ["Lente"]                     # 40 % < 60 %
    assert not any(x["alarming"] for x in money(World(GOOD, SLOW), actor(payment_alert=40)).whole()["by_school"])


def test_a_school_without_finance_is_named_and_not_asked():
    world = World(GOOD, SLOW); world.modules[SLOW.id] = NO_MONEY
    d = money(world).whole()
    assert world.asked == [GOOD.id] and [(m["name"], m["why"]) for m in d["missing"]] == [("Lente", "Cette école n’utilise pas la partie Finance")]
    assert money(world).school(SLOW.id)["missing"] == "Cette école n’utilise pas la partie Finance"


def test_another_organisation_s_school_is_never_opened():
    world = World(GOOD)
    for ask in (lambda: money(world).school(uuid4()), lambda: pupils(world).of_class(uuid4(), uuid4()), lambda: pupils(world).named(uuid4(), "test"), lambda: pupils(world).one(uuid4(), uuid4())):
        with pytest.raises(NotFound):
            ask()
    assert world.asked == []


def test_an_observer_reads_the_money_but_never_a_name():
    world = World(GOOD); watcher = actor(role=OBSERVER)
    assert money(world, watcher).whole()["total"]["fees"]
    for ask in (lambda q: q.of_class(GOOD.id, uuid4()), lambda q: q.named(GOOD.id, "test"), lambda q: q.one(GOOD.id, uuid4())):
        with pytest.raises(RuleViolation):
            ask(pupils(world, watcher))


@pytest.fixture()
def inside():
    world, room_id = World(GOOD), uuid4()
    world.pupils = [Pupil(uuid4(), "Amani Un", "A1", "F", room_id, "1re"), Pupil(uuid4(), "Baraka Deux", "A2", "M", room_id, "1re", abandoned=True),
                    Pupil(uuid4(), "Chance Trois", "A3", "M", room_id, "1re", validated=False)]
    return world, room_id


def test_a_class_by_name_says_who_left(inside):
    world, room_id = inside
    assert [(p["name"], p["state"]) for p in pupils(world).of_class(GOOD.id, room_id)["items"]] == [("Amani Un", "PRESENT"), ("Baraka Deux", "LEFT"), ("Chance Trois", "PRESENT")]


def test_when_the_movements_are_closed_who_left_is_not_shown(inside):
    world, room_id = inside
    reader = pupils(world, actor(sees={"HEADCOUNTS", "PUPIL_NAMES", "ENTER_SCHOOL"}))
    d = reader.of_class(GOOD.id, room_id)
    assert [p["name"] for p in d["items"]] == ["Amani Un", "Chance Trois"] and "state" not in d["items"][0]
    with pytest.raises(NotFound):
        reader.one(GOOD.id, world.pupils[1].id)


def test_each_part_of_a_file_follows_its_own_setting(inside):
    world, _ = inside; who = world.pupils[0].id
    everything = pupils(world).one(GOOD.id, who)
    assert {"guardians", "money", "results", "presence"} <= everything.keys() and everything["money"]["late"] == [{"currency": "CDF", "amount": "30"}]
    names_only = pupils(world, actor(COORDINATION, sees={"HEADCOUNTS", "PUPIL_NAMES", "ENTER_SCHOOL", "MONEY"})).one(GOOD.id, who)
    assert names_only.keys() == {"pupil", "validated"}
    world.modules[GOOD.id] = NO_MONEY
    assert "money" not in pupils(world).one(GOOD.id, who)


def test_names_without_the_right_to_enter_open_no_file(inside):
    world, room_id = inside
    reader = pupils(world, actor(sees={"HEADCOUNTS", "PUPIL_NAMES"}))
    assert reader.of_class(GOOD.id, room_id)["items"]
    with pytest.raises(RuleViolation):
        reader.one(GOOD.id, world.pupils[0].id)


def test_a_draft_enrolment_opens_without_breaking(inside):
    world, _ = inside
    assert pupils(world).one(GOOD.id, world.pupils[2].id).keys() == {"pupil", "validated", "guardians"}


def test_a_search_needs_two_letters(inside):
    world, _ = inside
    with pytest.raises(RuleViolation):
        pupils(world).named(GOOD.id, " a ")
    assert [p["name"] for p in pupils(world).named(GOOD.id, "amani")["items"]] == ["Amani Un"]


# ---------------------------------------------------------------------------------------------------------- reading, paper
def test_one_school_in_trouble_does_not_stop_the_others():
    class Broken:
        def tenant_transaction(self, **_): raise RuntimeError("base arrêtée")
    assert [s.state for s in PostgresSchoolAccounts(Broken()).of([{"id": uuid4(), "name": n} for n in "AB"])] == [UNREADABLE, UNREADABLE]


def test_the_paper_says_the_same_as_the_screen():
    def words(pdf): return " ".join(" ".join(p.extract_text() for p in PdfReader(BytesIO(pdf)).pages).split())
    text = words(money_pdf(money(World(GOOD, SLOW)).whole()))
    for expected in ("Groupe Espoir", "Argent de l’organisation", "Francs congolais", "Dollars", "62,5 %", "Lente"):
        assert expected in text
    assert "Lente" not in words(money_pdf(money(World(GOOD, SLOW)).school(GOOD.id)))


# ------------------------------------------------------------------------------------------------------- subscription invoices
def test_an_invoice_total_is_a_rule_of_the_domain():
    assert invoice_total(D(100), discount=D(30), fees=D(5)) == D(75)
    with pytest.raises(RuleViolation):
        invoice_total(D(100), discount=D(106), fees=D(5))


@pytest.mark.parametrize(("amount", "currency", "paid", "words"), [("10", "CDF", "0", "devise"), ("10", "USD", "100", "entièrement"), ("61", "USD", "40", "60")])
def test_a_payment_typed_by_hand_is_refused_with_its_reason(amount, currency, paid, words):
    with pytest.raises(RuleViolation, match=words) as refused:
        settle_by_hand(D(amount), currency, {"total": "100", "paid_total": paid, "currency": "USD"})
    assert refused.value.status == 409


def test_a_payment_typed_by_hand_completes_the_invoice():
    done = settle_by_hand(D(60), "USD", {"total": "100", "paid_total": "40", "currency": "USD"})
    assert (done.paid_total, done.complete) == (D(100), True)
