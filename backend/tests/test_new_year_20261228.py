"""« Préparer la nouvelle année »: the rules and the order, without database."""
from datetime import date
from uuid import uuid4

import pytest

from edusync.modules.settings.application.new_year import NewYearQueries, PrepareYear, PrepareYearHandler
from edusync.modules.settings.domain.new_year import SAME, TO_CONFIRM, YearSpan, check_years, kept_in_force, left_to_do, moved, price_status
from edusync.modules.settings.ports.new_year import Price

OLD = YearSpan(date(2026, 9, 7), date(2027, 7, 2), "ACTIVE")
NEW = YearSpan(date(2027, 9, 6), date(2028, 7, 1))


def test_a_price_keeps_its_place_in_the_school_year():
    assert moved(date(2027, 1, 10), OLD, NEW) == date(2028, 1, 10)
    assert moved(date(2026, 8, 15), OLD, NEW) == NEW.start            # in force since the holidays
    assert moved(None, OLD, NEW) == moved(OLD.start, OLD, NEW) == moved(date(2026, 9, 1), OLD, NEW) == NEW.start
    assert moved(date(2027, 7, 2), OLD, NEW) == NEW.end
    assert moved(date(2028, 2, 29), YearSpan(date(2027, 9, 1), date(2028, 7, 1)), YearSpan(date(2028, 9, 1), date(2029, 7, 1))) == date(2029, 2, 28)


def test_only_a_later_year_in_preparation_receives():
    assert check_years(OLD, NEW) == (OLD, NEW)
    for source, target, error in ((None, NEW, LookupError), (OLD, None, LookupError), (NEW, OLD, ValueError), (OLD, OLD, ValueError),
                                  (NEW, YearSpan(OLD.start, OLD.end), ValueError), (OLD, YearSpan(NEW.start, NEW.end, "ACTIVE"), ValueError)):
        with pytest.raises(error):
            check_years(source, target)


def test_a_price_stays_in_force_only_when_the_direction_said_so():
    assert price_status("ACTIVE", SAME) == "ACTIVE" and price_status("ACTIVE", TO_CONFIRM) == "PENDING_OFFICIAL"
    assert price_status("INACTIVE", SAME) == "INACTIVE"
    with pytest.raises(ValueError):
        price_status("ACTIVE", "MAYBE")


def test_what_is_left_depends_on_the_school():
    assert left_to_do({"PRICES": 3, "PROGRAMMES": 2}, TO_CONFIRM) == ["PRICES", "ACTIVATE", "CALENDAR", "TEACHERS"]
    assert left_to_do({"PRICES": 3, "PROGRAMMES": 0}, SAME) == ["ACTIVATE"] and left_to_do({}, TO_CONFIRM) == ["ACTIVATE"]
    assert left_to_do({"PRICES": 3}, TO_CONFIRM, arrivals_missing=True) == ["PRICES", "ARRIVALS", "ACTIVATE"]


def test_the_rule_of_the_arrivals_applies_only_when_the_direction_said_the_same():
    assert kept_in_force(SAME) and not kept_in_force(TO_CONFIRM)
    with pytest.raises(ValueError):
        kept_in_force("MAYBE")


class Years:
    def __init__(self, spans): self.spans, self.done = spans, []
    def span(self, y): return self.spans.get(y)
    def counts(self, y): return {"PRICES": 2, "PROGRAMMES": 1}
    def prices(self, y): return [Price(uuid4(), date(2027, 1, 10), "ACTIVE"), Price(uuid4(), None, "ACTIVE")]
    def copy_price(self, p, target, day, status): self.done.append((day, status)); return True
    def arrivals_missing(self, y): return False
    def copy_arrivals(self, source, target, by, in_force): self.done.append(("arrivals", in_force)); return 1
    def __getattr__(self, name): return lambda *a: self.done.append(name) or 1


def test_the_classes_come_first_and_the_due_dates_only_with_the_same_prices():
    old, new, published = uuid4(), uuid4(), []
    for prices, out in ((SAME, [new]), (TO_CONFIRM, [])):
        years = Years({old: OLD, new: NEW}); published.clear()
        r = PrepareYearHandler(years, published.append).handle(PrepareYear(old, new, uuid4(), prices, TO_CONFIRM if prices == SAME else SAME))
        assert ("arrivals", prices == TO_CONFIRM) in years.done          # its own answer, not the one about the prices
        assert years.done[0] == "copy_classes" and published == out and r["carried"]["PRICES"] == 2
        assert (date(2028, 1, 10), price_status("ACTIVE", prices)) in years.done
    with pytest.raises(LookupError):
        NewYearQueries(Years({})).to_carry_over(old)
