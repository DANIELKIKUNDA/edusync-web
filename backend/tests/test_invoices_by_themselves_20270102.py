"""EduSync claims its own money: one invoice per period, a week before, and the right reminder on the right day (owner, 2027-01-02)."""
from datetime import date, datetime, timedelta
from decimal import Decimal
from uuid import uuid4

import pytest

from edusync.modules.subscriptions.application.renewal import RenewalHandler
from edusync.modules.subscriptions.domain.reminders import Claim, to_managers, to_school
from edusync.modules.subscriptions.domain.renewal import Period, Renewal, Step, due_day, periods_to_bill, refuse_twice, step_reached
from edusync.modules.subscriptions.domain.subscription import BillingCycle, SubscriptionStatus
from edusync.modules.subscriptions.ports.renewal import Running, Unpaid
from edusync.shared.domain.errors import RuleViolation

JAN = Period(date(2027, 1, 10), date(2027, 2, 10))
FEB = Period(date(2027, 2, 10), date(2027, 3, 10))


def sub(status=SubscriptionStatus.ACTIVE, *, automatic=True, price="50", current=JAN):
    return Renewal(status, BillingCycle.MONTHLY, current, automatic, Decimal(price))


def test_the_next_month_is_billed_one_week_before():
    assert periods_to_bill(sub(), [], date(2027, 2, 2)) == []
    assert periods_to_bill(sub(), [], date(2027, 2, 3)) == [FEB]
    assert due_day(FEB, date(2027, 2, 3)) == date(2027, 2, 10)


def test_a_period_is_billed_once_even_when_a_person_did_it_first():
    assert periods_to_bill(sub(), [FEB], date(2027, 2, 5)) == []
    assert periods_to_bill(sub(), [Period(date(2027, 2, 15), date(2027, 3, 15))], date(2027, 2, 5)) == []
    with pytest.raises(RuleViolation):
        refuse_twice(FEB, [FEB])
    refuse_twice(FEB, [JAN])


def test_a_school_that_does_not_pay_still_owes_the_following_month():
    march = Period(date(2027, 3, 10), date(2027, 4, 10))
    assert periods_to_bill(sub(SubscriptionStatus.LIMITED), [FEB], date(2027, 3, 4)) == [march]


def test_old_months_never_become_a_debt_by_themselves():
    old = sub(current=Period(date(2026, 9, 1), date(2026, 10, 1)))
    assert [p.start for p in periods_to_bill(old, [], date(2027, 1, 2))] == [date(2027, 1, 1)]      # not October, November, December


@pytest.mark.parametrize("status", [SubscriptionStatus.CANCELLED, SubscriptionStatus.EXPIRED, SubscriptionStatus.SUSPENDED])
def test_a_stopped_subscription_is_never_billed(status):
    assert periods_to_bill(sub(status), [], date(2027, 2, 10)) == []


def test_manual_renewal_and_free_offer_are_left_alone():
    assert periods_to_bill(sub(automatic=False), [], date(2027, 2, 10)) == []
    assert periods_to_bill(sub(price="0"), [], date(2027, 2, 10)) == []


def test_a_school_waiting_for_its_first_payment_gets_the_invoice_of_the_current_month():
    assert periods_to_bill(sub(SubscriptionStatus.PENDING_PAYMENT), [], date(2027, 1, 12)) == [JAN]


@pytest.mark.parametrize("days,step", [(-7, Step.ISSUED), (-3, Step.SOON), (-1, Step.SOON), (0, Step.DUE), (2, Step.DUE), (3, Step.LATE_3), (8, Step.LATE_7),
                                       (15, Step.LATE_15), (30, Step.LATE_30), (45, Step.LATE_30), (46, None)])
def test_the_reminder_of_the_day(days, step):
    due = date(2027, 2, 10)
    assert step_reached(due, due + timedelta(days=days)) is step


CLAIM = Claim("EDS-2027-00000001", "C.S. Les Amis", Decimal("50.00"), "USD", FEB, date(2027, 2, 10))


def test_the_words_name_the_school_the_amount_and_the_days():
    title, body = to_school(CLAIM, Step.LATE_3, date(2027, 2, 13))
    assert "retard" in title and "C.S. Les Amis" in body and "50 $" in body and "du 10/02/2027 au 09/03/2027" in body and "il y a 3 jours" in body
    assert "au plus tard le 10/02/2027" in to_school(CLAIM, Step.ISSUED, date(2027, 2, 3))[1]
    assert "+243" in to_managers(CLAIM, date(2027, 2, 13), "+243990000000")[1]


class Book:
    def __init__(self):
        self.issued, self.told, self.sid = [], set(), uuid4()

    def take_turn(self):
        return True

    def running(self):
        return [Running(self.sid, uuid4(), sub(), [p for p, _ in self.issued])]

    def issue(self, subscription_id, period, due_on):
        self.issued.append((period, due_on))

    def unpaid(self):
        return [Unpaid(self.sid, self.sid, None, CLAIM, frozenset(self.told))] if self.issued else []

    def note(self, invoice_id, step, people):
        self.told.add(step)


class Bell:
    def __init__(self, people=2):
        self.schools, self.chiefs, self.people = [], [], people

    def school(self, unpaid, step, title, body):
        self.schools.append(step)
        return self.people

    def managers(self, unpaid, step, title, body):
        self.chiefs.append(step)


def a_pass(book, bell, now):
    RenewalHandler(book, bell).issue(now.date())
    RenewalHandler(book, bell).remind(now)


def test_a_whole_month_without_anybody():
    book, bell = Book(), Bell()
    day = datetime(2027, 1, 20, 9)
    while day < datetime(2027, 3, 1):
        for hour in (2, 9, 9, 15):
            a_pass(book, bell, day.replace(hour=hour))
        day += timedelta(days=1)
    assert book.issued == [(FEB, date(2027, 2, 10))]
    assert bell.schools == [Step.ISSUED, Step.SOON, Step.DUE, Step.LATE_3, Step.LATE_7, Step.LATE_15]
    assert bell.chiefs == [Step.LATE_3, Step.LATE_7, Step.LATE_15]


def test_a_school_where_nobody_can_be_told_is_given_to_the_managers():
    book, bell = Book(), Bell(people=0)
    for _ in range(3):
        a_pass(book, bell, datetime(2027, 2, 3, 9))
    assert bell.chiefs == [Step.ISSUED]
    title, body = to_managers(CLAIM, date(2027, 2, 3), "+243990000000", reached=False)
    assert "retard" not in title and "pour le 10/02/2027" in body and "appelez-la" in body


def test_no_phone_rings_at_night():
    book, bell = Book(), Bell()
    a_pass(book, bell, datetime(2027, 2, 3, 22))
    assert book.issued and bell.schools == []
