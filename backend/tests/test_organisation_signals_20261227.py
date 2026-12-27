"""The alerts of an organisation (owner, 2026-12-27): what is told, what is not, once, to whom. No database here."""
from __future__ import annotations

from dataclasses import replace
from datetime import date, datetime, timedelta
from decimal import Decimal as D
from uuid import uuid4

import pytest

from edusync.modules.attendance.domain.school_days import DayOff, SchoolDays
from edusync.modules.effectifs.domain.models import FGT
from edusync.modules.organisations.application.signals import SeenHandler, SignalQueries
from edusync.modules.organisations.application.watch import WatchHandler
from edusync.modules.organisations.domain.figures import NO_OPTION, UNREADABLE, ClassFigures, Heading, SchoolFigures
from edusync.modules.organisations.domain.followup import Signal, follow, is_new, is_time, ring, visible
from edusync.modules.organisations.domain.members import OBSERVER, RESPONSIBLE, OrganisationActor
from edusync.modules.organisations.domain.money import ClassMoney, Fees, SchoolMoney
from edusync.modules.organisations.domain.organisation import COORDINATION, PRIVATE, PUBLIC
from edusync.modules.organisations.domain.policy import MONEY, Policy
from edusync.modules.organisations.domain.signals import (ABSENCES, CALLS, CANCELLED, CROWDED, DESK_OPEN, DROPOUTS, PAYMENTS, SHRINKING, SILENT, SLOWING, SUBJECT_OF, SUCCESS, URGENT, WATCH,
                                                          Before, ClassResult, Observation, Observed, SchoolLife, last_school_days, observe)
from edusync.modules.organisations.ports.watch import Told
from edusync.modules.school_modules.domain.catalog import FINANCE, PEDAGOGY
from edusync.shared.application.phones import Call, ring_phones

TODAY = date(2026, 11, 18)                     # a Wednesday
YEAR = "2026-2027"
DAYS = SchoolDays(date(2026, 9, 7), date(2027, 7, 2), off=(DayOff("Toussaint", date(2026, 11, 2), date(2026, 11, 2)), DayOff("Noël", date(2026, 12, 21), date(2027, 1, 8))))
PRIMARY, P1, ALL = Heading("PRIMAIRE", "Primaire", 20), Heading("P1", "1re primaire", 110), frozenset(SUBJECT_OF.values())
POLICY = Policy.model(PRIVATE)


def room(pupils, gone=0, label="1re A"):
    active, left = FGT(pupils, 0, pupils), FGT(gone, 0, gone)
    return ClassFigures(uuid4(), label, PRIMARY, P1, NO_OPTION, active + left, left, FGT(), active)


def money(due, paid):
    fees = Fees("CDF", D(due), D(paid), D(due), D(min(due, paid)))
    return SchoolMoney.read(uuid4(), "x", YEAR, [ClassMoney(uuid4(), "1re A", PRIMARY, (fees,))], [])


def school(name="École Une", rooms=None, life=None, *, paid=90, before=None, sees=ALL):
    figures = SchoolFigures.read(uuid4(), name, "Goma", YEAR, rooms or [room(50), room(50, label="1re B")])
    return Observed(figures.id, name, sees, figures, life or SchoolLife(TODAY, DAYS), money(100, paid), before)


def found(*schools, policy=POLICY, today=TODAY): return {(o.kind, o.level): o for o in observe(schools, policy, today) if o.school_id == schools[0].id}


CALM = school("École Calme")


# ------------------------------------------------------------------------------------------------------------- what is told
def test_a_school_like_the_others_says_nothing():
    assert observe([CALM, school("École Douce")], POLICY, TODAY) == []


@pytest.mark.parametrize(("pupils", "gone", "level"), [(88, 12, URGENT), (95, 5, WATCH), (8, 2, None), (97, 3, None), (99, 1, None)])
def test_dropouts_are_compared_and_two_pupils_are_never_an_alert(pupils, gone, level):
    seen = found(school(rooms=[room(pupils // 2, gone), room(pupils - pupils // 2)]), CALM)
    assert [k for k in seen] == ([(DROPOUTS, level)] if level else [])
    if level:
        assert "contre 0 % en moyenne dans vos autres écoles" in seen[DROPOUTS, level].body and seen[DROPOUTS, level].measure == gone


def test_a_school_alone_has_nobody_to_be_compared_with():
    assert found(school(rooms=[room(45, 5), room(50)])) == {}
    assert "autres écoles" not in found(school(rooms=[room(80, 20)]))[DROPOUTS, URGENT].body


def test_a_fall_of_the_headcount_is_read_in_the_same_year_only():
    fewer = [room(60)]
    assert found(school(rooms=fewer, before=Before(YEAR, 70, None)), CALM)[SHRINKING, WATCH].body == "10 élèves de moins qu’il y a un mois (70, puis 60)."
    assert found(school(rooms=fewer, before=Before("2025-2026", 70, None)), CALM) == {} and found(school(rooms=fewer, before=Before(YEAR, 62, None)), CALM) == {}


def test_the_fullest_class_is_named():
    one = found(school(rooms=[room(71, label="1re A"), room(84, label="2e B")]))[CROWDED, WATCH]
    assert one.body == "2e B a 84 élèves. 2 classes ont 70 élèves ou plus." and found(school(rooms=[room(69)])) == {}


def test_silence_counts_school_days_never_the_holidays():
    ago = SchoolLife(date(2026, 11, 10), DAYS)
    assert found(school(life=ago)) [SILENT, WATCH].measure == 5
    assert found(school(life=ago), today=TODAY - timedelta(days=1)) == {}                              # four days
    assert found(school(life=ago), today=date(2026, 11, 21)) == {}                                     # a Saturday: not today
    assert found(school(life=SchoolLife(None, DAYS))) == {} and found(school(life=SchoolLife(date(2026, 1, 1), None))) == {}
    unsure = replace(DAYS, off=())                                                                       # no holiday written: longer patience
    assert found(school(life=replace(ago, days=unsure))) == {} and found(school(life=SchoolLife(date(2026, 10, 20), unsure)))
    assert found(school(life=SchoolLife(date(2026, 12, 18), DAYS)), today=date(2027, 1, 11)) == {}
    forgotten = replace(DAYS, off=DAYS.off[:1])                                                         # Christmas not written
    assert found(school(life=SchoolLife(date(2026, 12, 18), forgotten)), today=date(2027, 1, 7)) == {}


def test_calls_are_asked_only_from_a_school_that_calls():
    assert last_school_days(DAYS, TODAY) == [date(2026, 11, d) for d in (11, 12, 13, 16, 17)]
    life = SchoolLife(TODAY, DAYS, calls=4, ever_called=True)
    assert found(school(life=life))[CALLS, WATCH].body == "6 appels sur 10 n’ont pas été faits pendant les derniers jours de classe."
    assert found(school(life=replace(life, calls=5))) == {} and found(school(life=replace(life, ever_called=False))) == {} and found(school(life=replace(life, calls=0))) == {}


@pytest.mark.parametrize(("marks", "absent", "level"), [(1000, 100, URGENT), (1000, 60, WATCH), (1000, 40, None), (199, 100, None)])
def test_absences_need_enough_marks(marks, absent, level):
    other = school("École Calme", life=SchoolLife(TODAY, DAYS, marks=1000, absent=20))
    seen = found(school(life=SchoolLife(TODAY, DAYS, marks=marks, absent=absent)), other)
    assert list(seen) == ([(ABSENCES, level)] if level else [])


def test_results_are_compared_at_the_same_level_and_the_same_period():
    def results(rate, level="P1", column="P1"): return SchoolLife(TODAY, DAYS, results=(ClassResult(level, "1re primaire", column, "1re période", 20, rate // 5),))
    low = school(life=results(40))
    assert found(low, school("B", life=results(80)))[SUCCESS, WATCH].body == "1re primaire, 1re période : 40 % de réussite, contre 80 % en moyenne dans vos autres écoles."
    assert found(low, school("B", life=results(80, level="P2"))) == {} and found(low, school("B", life=results(80, column="P2"))) == {} and found(low, school("B", life=results(55))) == {}
    assert found(low) == {}


def test_payments_use_the_limit_of_the_organisation():
    assert found(school(paid=59), CALM)[PAYMENTS, URGENT].body == "59 % payé sur ce qui est déjà à payer, contre 90 % en moyenne dans vos autres écoles. Votre alerte est à 60 %."
    assert found(school(paid=60), CALM) == {}


def test_a_new_month_to_pay_that_lowers_everybody_is_not_an_alert():
    falling, also = school(paid=65, before=Before(YEAR, 100, 10.0)), school("B", paid=66, before=Before(YEAR, 100, 10.0))
    still = school("C", before=Before(YEAR, 100, 10.0))
    assert found(falling, also) == {} and list(found(falling, still)) == [(SLOWING, WATCH)] and found(falling) == {}


def test_the_cash_desk():
    life = SchoolLife(TODAY, DAYS, receipts=60, cancelled=5, desk_open_since=TODAY - timedelta(days=2))
    assert set(found(school(life=life))) == {(CANCELLED, URGENT), (DESK_OPEN, URGENT)}
    assert found(school(life=replace(life, receipts=101, desk_open_since=TODAY - timedelta(days=1)))) == {}


def test_what_cannot_be_seen_or_read_says_nothing():
    bad = SchoolLife(TODAY, DAYS, receipts=5, cancelled=5, desk_open_since=date(2026, 11, 1))
    assert found(school(life=bad, paid=10, sees=ALL - {MONEY})) == {}
    down = SchoolFigures(uuid4(), "École Muette", "", UNREADABLE)
    assert observe([Observed(down.id, down.name, ALL, down)], POLICY, TODAY) == []


# ------------------------------------------------------------------------------------------------------------- once, not twice
def seen(kind=DROPOUTS, level=WATCH, measure=10.0, school_id=CALM.id): return Observation(school_id, kind, level, measure, "Titre", "Corps")
def signal(day=TODAY, **k): return replace(Signal.new(seen(**k), day), id=uuid4())


def test_a_problem_is_told_once_then_only_when_it_gets_worse():
    old = signal(day=TODAY - timedelta(days=3))
    def told(**k): return follow([old], [seen(**k)], [CALM], TODAY).told
    assert follow([], [seen()], [CALM], TODAY).told and told() == () and told(measure=12.0) == ()
    assert told(measure=12.5)[0].told_measure == 12.5 and told(level=URGENT)[0].told_level == URGENT
    assert follow([replace(old, level=URGENT, told_level=URGENT)], [seen(level=WATCH)], [CALM], TODAY).told == ()


def test_a_problem_is_settled_after_two_calm_days_and_never_because_the_school_was_unreadable():
    def settled(old, school): return [s.settled_on for s in follow([old], [], [school] if school else [], TODAY).kept]
    old = signal(day=TODAY - timedelta(days=2))
    assert settled(old, CALM) == [TODAY] and settled(signal(day=TODAY - timedelta(days=1)), CALM) == []
    assert settled(old, replace(CALM, figures=SchoolFigures(CALM.id, CALM.name, "", UNREADABLE))) == []
    assert settled(old, None) == [TODAY]


# ------------------------------------------------------------------------------------------------------------- to whom, and how
def actor(kind=PRIVATE, role=RESPONSIBLE, policy=None): return OrganisationActor(uuid4(), uuid4(), "ORG-1", "Groupe", role, policy or Policy.model(kind))


@pytest.mark.parametrize("kind", [COORDINATION, PUBLIC])
def test_a_coordination_never_hears_of_money(kind):
    cash = signal(kind=PAYMENTS, level=URGENT)
    assert visible(actor(kind), [cash]) == [] and ring(actor(kind), [cash], [cash], TODAY) is None and ring(actor(), [cash], [cash], TODAY)


def test_the_phone_rings_at_once_for_what_is_urgent_and_on_monday_for_the_rest():
    monday = date(2026, 11, 16)
    high, low = signal(kind=PAYMENTS, level=URGENT), signal(kind=CROWDED)
    assert ring(actor(), [low], [low], TODAY) is None and ring(actor(), [high, low], [high, low], TODAY) == "1 alerte urgente dans vos écoles"
    assert ring(actor(), [], [high, low], monday) == "Résumé de la semaine : alertes, 1 urgente et 1 à surveiller"
    assert ring(actor(), [], [], monday) == "Résumé de la semaine : rien à signaler"


def test_the_urgent_come_first_then_what_waits_the_longest():
    a, b, c = signal(kind=CROWDED), signal(kind=CROWDED, day=TODAY - timedelta(days=9)), signal(kind=DROPOUTS, level=URGENT)
    assert visible(actor(), [a, b, c]) == [c, b, a]


def test_new_means_told_since_the_page_was_opened():
    s, at = signal(), lambda h, d=TODAY: datetime(d.year, d.month, d.day, h)
    assert is_new(s, None, at(7)) and is_new(s, at(6), at(7)) and not is_new(s, at(8), at(7)) and is_new(s, at(8, TODAY - timedelta(days=1)), at(7))
    assert not is_new(replace(s, settled_on=TODAY), None, at(7))


def test_nobody_is_woken_at_night():
    assert [is_time(datetime(2026, 11, 18, h)) for h in (6, 7, 19, 20)] == [False, True, True, False]


# ------------------------------------------------------------------------------------------------------------- the daily pass
class World:
    def __init__(self, *schools, people=()):
        self.schools_, self.people_ = list(schools), list(people); self.days, self.signals, self.rung, self.measured, self.opened_ = set(), {}, [], [], []
    def take_day(self, today): new = today not in self.days; self.days.add(today); return new
    def policy(self): return POLICY
    def before(self, today): return {}
    def measure(self, schools, today): self.measured += [(s.id, s.pupils, s.unpaid) for s in schools]
    def open_signals(self): return [s for s in self.signals.values() if s.settled_on is None]
    def keep(self, signals):
        for s in signals: s = replace(s, id=s.id or uuid4()); self.signals[s.id] = s
    def people(self): return self.people_
    def ring(self, user_id, words): self.rung.append((user_id, words))
    def schools(self, organisation_id, q=None): return [{"id": s.id, "name": s.name, "modules": (FINANCE, PEDAGOGY)} for s in self.schools_]
    def told(self, organisation_id, user_id): return Told(datetime(2026, 11, 18, 7), None)
    def recent(self, organisation_id, since): return [(s, "École Une") for s in self.signals.values()]
    def opened(self, organisation_id, user_id): self.opened_.append(user_id)


class Reads:
    def __init__(self, world, part): self.world, self.part = world, part
    def of(self, rows, today=None): return [getattr(next(s for s in self.world.schools_ if s.id == r["id"]), self.part) for r in rows]


def watch(world, day=TODAY, hour=8): return WatchHandler(world, world, Reads(world, "figures"), Reads(world, "money"), Reads(world, "life"))(uuid4(), datetime(day.year, day.month, day.day, hour))


def test_the_watch_runs_once_a_day_and_rings_only_what_each_may_see():
    owner, watcher = actor(), actor(COORDINATION)
    w = World(school(paid=20), CALM, people=[owner, watcher])
    assert watch(w, hour=5) is None and not w.days
    assert watch(w) == 1 and w.rung == [(owner.user_id, "1 alerte urgente dans vos écoles")] and watch(w) is None
    assert watch(w, TODAY + timedelta(days=1)) == 0 and len(w.signals) == 1 and [m[1:] for m in w.measured[:2]] == [(100, 80.0), (100, 10.0)]


def test_the_page_groups_and_says_what_is_new():
    w = World(school(paid=20), CALM); watch(w)
    page = SignalQueries(w, actor(role=OBSERVER)).mine(TODAY)
    assert page["unseen"] == 1 and page["open"][0]["opens"] == "money" and page["open"][0]["urgent"] and page["settled"] == []
    assert SignalQueries(w, actor(PUBLIC)).mine(TODAY)["open"] == []
    me = actor(); SeenHandler(w, me)(); assert w.opened_ == [me.user_id]


def test_an_organisation_without_school_is_left_in_peace():
    w = World(people=[actor()])
    assert watch(w, date(2026, 11, 16)) == 0 and w.rung == []


def test_a_dead_phone_is_forgotten():
    class Q:
        log = []
        def settle(self, i, state, retry_in=None): self.log.append((i, state))
        def device_used(self, d): self.log.append(("used", d))
        def forget_device(self, d, why): self.log.append(("gone", d))
    q = Q(); ring_phones(q, Call("n", "t", 0, [("a", "x"), ("b", "y")]), lambda d, *_: "SENT" if d == "a" else "INVALID_TOKEN")
    assert q.log == [("used", "a"), ("gone", "b"), ("n", "SENT")]
