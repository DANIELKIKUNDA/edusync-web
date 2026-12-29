"""The 30 free days, the prices, and a late subscription that closes nothing."""
from datetime import date, timedelta
from uuid import uuid4

from edusync.bootstrap.settings import Settings
from edusync.modules.school_modules.domain.catalog import FINANCE, PARENTS, PEDAGOGY, V1_MODULES, monthly_price
from edusync.modules.subscriptions.application.trial import BeginTrialHandler, TrialQueries
from edusync.modules.subscriptions.domain.billing import modules_end, modules_status
from edusync.modules.subscriptions.domain.subscription import SubscriptionStatus
from edusync.modules.subscriptions.domain.trial import Trial

START = date(2026, 12, 29)


class Book:
    def __init__(self, *rows, modules=V1_MODULES): self.rows, self.trials, self.active = list(rows), {}, modules
    def begin(self, school_id, trial): self.trials.setdefault(school_id, trial)
    def of(self, school_id): return self.trials.get(school_id)
    def modules(self, school_id): return self.active
    def all(self): return self.rows


def test_thirty_days_count_the_first_and_the_last():
    trial = Trial.begin(START)
    assert trial.last_day == date(2027, 1, 27)
    assert [trial.days_left(START + timedelta(days=n)) for n in (-1, 0, 1, 29, 30, 90)] == [30, 30, 29, 1, 0, 0]


def test_the_school_reads_its_days_its_formula_and_its_price():
    school, book = uuid4(), Book(modules={*V1_MODULES, PEDAGOGY})
    BeginTrialHandler(book).begin(school, START)
    assert TrialQueries(book).of(school, START) == {"starts_on": "2026-12-29", "last_day": "2027-01-27", "days_left": 30,
                                                     "formula": "Finance + Pédagogie", "monthly_price": "50", "currency": "USD"}
    assert TrialQueries(book).of(uuid4(), START) is None


def test_the_platform_sees_first_the_trials_that_end_first():
    row = lambda name, start: {"school_id": uuid4(), "name": name, "phone": None, "trial": Trial.begin(start), "modules": [FINANCE]}  # noqa: E731
    out = TrialQueries(Book(row("Tard", START), row("Tôt", START - timedelta(days=40)))).all(START)
    assert [(r["school_name"], r["days_left"]) for r in out] == [("Tôt", 0), ("Tard", 30)]


def test_the_prices_of_the_owner():
    sold = {(FINANCE,): 30, (PEDAGOGY,): 30, (FINANCE, PEDAGOGY): 50, (FINANCE, PARENTS): 45, (PEDAGOGY, PARENTS): 45, (FINANCE, PEDAGOGY, PARENTS): 75}
    assert all(monthly_price({"CORE_SCHOOL", *codes}) == price for codes, price in sold.items())
    assert monthly_price({"CORE_SCHOOL"}) is None and monthly_price({PARENTS}) is None


def test_a_late_subscription_closes_nothing_unless_the_owner_decides():
    assert Settings.__dataclass_fields__["subscription_blocking"].default is False if hasattr(Settings, "__dataclass_fields__") else Settings().subscription_blocking is False
    late = SubscriptionStatus.LIMITED
    assert modules_status(late, blocking=False) == "ACTIVE" and modules_end(START, 10, blocking=False) is None
    assert modules_status(late, blocking=True) == "SUSPENDED" and modules_end(START, 10, blocking=True) == date(2027, 1, 8)
