"""Rappels automatiques: which evening, to whom, in which words — without database."""
from datetime import date, datetime
from decimal import Decimal

import pytest

from edusync.modules.attendance.domain.school_days import DayOff, SchoolDays
from edusync.modules.parents.application.reminders import plan, remind
from edusync.modules.parents.domain import notices as say
from edusync.modules.parents.domain.money import Charge
from edusync.modules.parents.domain.reminders import EVE, MONTH, SOON, Family, Rhythm, Step, disturb, steps_of, to_pay, tonight, upcoming, words
from edusync.modules.parents.ports.notices import Reader
from edusync.modules.parents.ports.reminders import Owing

YEAR = SchoolDays(date(2026, 9, 1), date(2027, 7, 1), off=(DayOff("Congé de Noël", date(2026, 12, 22), date(2027, 1, 9)),))
ON = Rhythm(on=True)
fee = lambda label, due, left=45000, cur="CDF": Charge(label, cur, Decimal(left), Decimal(0), due)          # noqa: E731
OCT, NOV, DEC, TEXTBOOK = fee("Octobre", date(2026, 10, 31)), fee("Novembre", date(2026, 11, 30)), fee("Décembre", date(2026, 12, 31)), fee("Manuels", None, 10, "USD")


def evenings(rhythm, month):
    return [(s.code, s.on.isoformat(), s.stop.isoformat() if s.stop else None) for s in steps_of(rhythm, YEAR, month)]


def test_the_three_evenings_of_a_month_follow_the_school_calendar():
    # the 5th of December 2026 is a Saturday: the school checks on Monday 7
    assert evenings(ON, date(2026, 11, 1)) == [(MONTH, "2026-11-25", "2026-12-07"), (SOON, "2026-12-04", "2026-12-07"), (EVE, "2026-12-06", "2026-12-07")]
    # Christmas holidays: before leaving, then around the return on the 11th
    assert evenings(ON, date(2026, 12, 5)) == [(MONTH, "2026-12-21", "2027-01-11"), (SOON, "2027-01-08", "2027-01-11"), (EVE, "2027-01-10", "2027-01-11")]
    assert evenings(ON, date(2026, 10, 1))[-1] == (EVE, "2026-11-04", "2026-11-05")                       # « le 4 au soir »


def test_a_school_that_sends_nobody_home_never_says_so():
    soft = Rhythm(on=True, turns_away=False)
    assert [c for c, _, _ in evenings(soft, date(2026, 10, 1))] == [MONTH, SOON]
    assert "garder" not in "".join(words("X", [OCT], s, soft).body for s in steps_of(soft, YEAR, date(2026, 10, 1)))


def test_the_last_month_of_the_year_has_no_day_of_check():
    assert evenings(ON, date(2027, 6, 1)) == [(MONTH, "2027-06-25", None)]
    assert evenings(ON, date(2027, 7, 1)) == [(MONTH, "2027-07-01", None)]                               # the last day of the year, for whoever still owes
    assert "dès que possible" in words("X", [OCT], Step(MONTH, date(2027, 6, 25), None), ON).body


def test_nothing_leaves_before_the_school_switches_on():
    assert tonight(Rhythm(), YEAR, date(2026, 11, 25)) is None
    assert tonight(ON, YEAR, date(2026, 11, 25))[1].code == MONTH and tonight(ON, YEAR, date(2026, 11, 26)) is None
    assert [s.on for _, s in upcoming(ON, YEAR, date(2026, 12, 25))] == [date(2027, 1, 8), date(2027, 1, 10), date(2027, 1, 25)]
    for wrong in (Rhythm(reminder_day=30), Rhythm(stop_day=0)):
        with pytest.raises(ValueError):
            wrong.checked()


def test_what_is_asked():
    month, soon, eve = steps_of(ON, YEAR, date(2026, 11, 1))
    all_ = [TEXTBOOK, OCT, NOV, DEC, Charge("Septembre", "CDF", Decimal(5), Decimal(5), date(2026, 9, 30))]
    names = lambda step: [c.label for c in to_pay(all_, step, date(2026, 11, 1))]          # noqa: E731
    assert names(month) == ["Manuels", "Octobre", "Novembre"] and names(soon) == names(eve) == ["Octobre", "Novembre"]        # never December, not consumed yet


def test_the_words_of_the_eve_are_firm_polite_and_exact():
    eve = steps_of(ON, YEAR, date(2026, 10, 1))[-1]
    w = words("Moïse KALENGA", [OCT], eve, ON)
    assert w.title == "À régler avant demain, jeudi 5 novembre"
    for part in ("Moïse KALENGA, il reste à payer : Octobre (45 000 FC)", "garder l’enfant à la maison", "régulariser", "Si vous venez de payer"):
        assert part in w.body, part
    many = words("X", [fee("Un très long nom de frais scolaire, avec beaucoup de mots " * 2, date(2026, 9, 1))] * 12 + [TEXTBOOK], eve, ON)
    assert len(many.body) <= 1000 and len(many.title) <= 120 and "540 000 FC et 10 USD" in many.body and "et 7 autres frais" in many.body


@pytest.mark.parametrize("family,step,rings", [
    (Family(), EVE, True), (Family(by_salary=True), MONTH, False), (Family(promised_on=date(2026, 11, 4)), EVE, False), (Family(promised_on=date(2026, 11, 3)), EVE, True),
    (Family(arranged=True), EVE, False), (Family(arranged=True), MONTH, True)])
def test_who_is_left_alone(family, step, rings):
    assert disturb(family, Step(step, date(2026, 11, 4), None), date(2026, 11, 4)) is rings


class Work:
    def __init__(self, owing=(), free=True, rhythm=ON): self.o, self.free, self.r, self.written, self.closed = list(owing), free, rhythm, [], None
    def take_evening(self, school_id, day): free, self.free = self.free, False; return free
    def close_evening(self, school_id, day, step, told): self.closed = (step, told)
    def rhythm(self, *a): return self.r
    def days(self, *a): return YEAR
    def owing(self, school_id): return self.o
    def write(self, fact, words): self.written.append((fact.kind, fact.source_key, fact.to.guardian_id, words.title))


def test_the_evening_is_told_once_to_each_parent_who_owes():
    dad, mum, quiet = (Reader("s", g, "p", "Moïse") for g in ("dad", "mum", "quiet"))
    owing = [Owing((dad, mum), (OCT,), Family()), Owing((quiet,), (DEC,), Family()), Owing((quiet,), (OCT,), Family(by_salary=True))]
    w, at = Work(owing), datetime(2026, 11, 4, 17, 5)
    assert remind(w, "s", datetime(2026, 11, 4, 9)) == remind(w, "s", datetime(2026, 11, 4, 22)) == 0 and w.free          # neither in the morning nor at night
    assert remind(w, "s", at) == 2 and w.closed == (EVE, 2) and remind(w, "s", at) == 0
    assert [(k, s, g) for k, s, g, _ in w.written] == [(say.FEES, "EVE:2026-10", "dad"), (say.FEES, "EVE:2026-10", "mum")]
    ordinary = Work(owing)
    assert remind(ordinary, "s", datetime(2026, 11, 3, 18)) == 0 and ordinary.closed == (None, 0)


def test_the_school_reads_the_words_before_switching_on():
    p = plan(Rhythm(), Work(), date(2026, 10, 20))
    assert p["on"] is False and [n["step"] for n in p["next"]] == [MONTH, SOON, EVE] and all("Moïse KALENGA" in n["body"] for n in p["next"])


def test_absences_and_lates_get_firmer_without_a_second_notice():
    day = date(2026, 11, 2)
    assert "sans motif connu" in say.absence("Moïse", day).body and "passer à l’école" not in say.absence("Moïse", day, 2).body
    assert "3e absence sans motif en 30 jours. Merci de passer à l’école" in say.absence("Moïse", day, 3).body
    assert say.late("Moïse", day).body.endswith("ce lundi 2 novembre.") and "4e retard" in say.late("Moïse", day, 4).body
