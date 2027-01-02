"""The days a question is about."""
from __future__ import annotations

from calendar import monthrange
from dataclasses import dataclass
from datetime import date, timedelta

from edusync.modules.questions.domain.question import Fee, Question, Span
from edusync.modules.questions.domain.vocabulary import MONTH_LABEL, MONTHS
from edusync.modules.questions.domain.words import plain


@dataclass(frozen=True, slots=True)
class Period:
    start: date
    end: date
    said: str


def month_of(month: int, year_start: date, year_end: date) -> tuple[date, date] | None:
    """The September of THIS school year. None when the school year has no such month."""
    for year in range(year_start.year, year_end.year + 1):
        first, last = date(year, month, 1), date(year, month, monthrange(year, month)[1])
        if first <= year_end and last >= year_start:
            return first, last
    return None


def period_of(q: Question, today: date, year_start: date, year_end: date) -> Period | None:
    """The day itself when nothing is said. None: a month that is not in the school year, or not yet begun."""
    if q.month:
        days = month_of(q.month, year_start, year_end)
        if days is None or days[0] > today:
            return None
        label = MONTH_LABEL[q.month]
        return Period(days[0], min(days[1], today), f"en {label}")
    if q.span is Span.YESTERDAY:
        return Period(today - timedelta(days=1), today - timedelta(days=1), "hier")
    if q.span is Span.WEEK:
        return Period(today - timedelta(days=today.weekday()), today, "cette semaine")
    if q.span is Span.MONTH:
        return Period(today.replace(day=1), today, "ce mois")
    if q.span is Span.LAST_WEEK:
        monday = today - timedelta(days=today.weekday() + 7)
        return Period(monday, monday + timedelta(days=6), "la semaine passée")
    if q.span is Span.LAST_MONTH:
        last = today.replace(day=1) - timedelta(days=1)
        return Period(last.replace(day=1), last, "le mois passé")
    if q.span is Span.YEAR:
        return Period(min(year_start, today), today, "depuis la rentrée")
    return Period(today, today, "aujourd’hui")


def before(q: Question, period: Period, today: date, year_start: date) -> Period | None:
    """The same length of time just before, so that two figures may be compared: the 1st to the 12th with the 1st to the 12th, never
    with a whole month. None: since the start of the year, or before it."""
    if q.span is Span.YEAR and not q.month:
        return None
    monthly = q.month is not None or q.span in (Span.MONTH, Span.LAST_MONTH)
    if monthly:
        last = period.start - timedelta(days=1)
        whole = period.end.day == monthrange(period.end.year, period.end.month)[1]
        end = last if whole else last.replace(day=min(period.end.day, last.day))
        found = Period(last.replace(day=1), end, f"en {MONTH_LABEL[last.month]}" + ("" if whole else ", aux mêmes dates"))
    elif q.span in (Span.WEEK, Span.LAST_WEEK):
        week = timedelta(days=7)
        found = Period(period.start - week, period.end - week, "la semaine d’avant" + (", aux mêmes jours" if q.span is Span.WEEK else ""))
    else:
        day = period.start - timedelta(days=1)
        found = Period(day, day, "la veille")
    return found if found.end >= year_start else None


def fee_tranche(fee: Fee, tranche: int) -> int | None:
    """The first, second… part of a fee paid in parts. None when this fee has no such part: its months are not parts."""
    parts = sorted(order for order, label in fee.periods if (plain(label).split() or [""])[0] not in MONTHS)
    return parts[tranche - 1] if 0 < tranche <= len(parts) else None


def in_parts(fees: tuple[Fee, ...]) -> tuple[Fee, ...]:
    return tuple(f for f in fees if fee_tranche(f, 1) is not None)


def fee_period(fees: tuple[Fee, ...], fee: Fee | None, month: int) -> int | None:
    """The period of the fees that bears the name of this month. None when there is none, or when the fees disagree."""
    orders = {order for f in ((fee,) if fee else fees) for order, label in f.periods if MONTHS.get((plain(label).split() or [""])[0]) == month}
    return orders.pop() if len(orders) == 1 else None
