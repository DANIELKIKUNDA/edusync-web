"""The month of the opening is asked, even when the year begins after the 1st."""
from datetime import date

from edusync.modules.finance_fee_tracking.domain.price_day import price_day


def test_the_month_of_the_opening_takes_the_price_of_the_opening_day():
    """Opening on 7 September, prices from 7 September: September, due on the 1st, is asked at that price."""
    assert price_day(date(2026, 9, 1), date(2026, 9, 7)) == date(2026, 9, 7)
    assert price_day(date(2026, 10, 1), date(2026, 9, 7)) == date(2026, 10, 1) and price_day(date(2026, 9, 1), date(2026, 9, 1)) == date(2026, 9, 1)
    assert price_day(date(2026, 8, 1), date(2026, 9, 7)) == date(2026, 8, 1)          # a month before the opening month: nothing changes
