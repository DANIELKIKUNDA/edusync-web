"""On which day the price of a month is read. Pure."""
from __future__ import annotations

from datetime import date


def price_day(due: date, opening: date) -> date:
    """A month is due on its 1st, but a school that opens on the 7th sets its prices from the 7th: the month of the opening takes
    the price of the opening day. Without this rule September was not asked at all."""
    return opening if (due.year, due.month) == (opening.year, opening.month) and due < opening else due
