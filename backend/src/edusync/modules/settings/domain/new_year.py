"""Preparing the next school year from the one before: what is taken over, what never is, what is left to do. Pure.

Never taken over: the calendar (the State publishes a new one each year), the teachers of each class (people change), and
everything that belongs to the pupils: enrollments, payments, marks, attendance."""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date

from edusync.modules.settings.domain.models import AcademicYearStatus

SAME, TO_CONFIRM = "SAME", "TO_CONFIRM"                  # the prices, the rule of the late arrivals: the same, or the direction changes them first
CLASSES, PRICES, DISCOUNTS, ADMISSION, PROGRAMMES, CRITERIA = "CLASSES", "PRICES", "DISCOUNTS", "ADMISSION", "PROGRAMMES", "CRITERIA"
ARRIVALS = "ARRIVALS"                                    # what a pupil who arrives during the year pays, for each monthly fee


@dataclass(frozen=True, slots=True)
class YearSpan:
    start: date
    end: date
    status: str = AcademicYearStatus.PREPARED


def check_years(source: YearSpan | None, target: YearSpan | None) -> tuple[YearSpan, YearSpan]:
    if source is None or target is None:
        raise LookupError("Année scolaire introuvable")
    if target.status != AcademicYearStatus.PREPARED:
        raise ValueError("On ne reprend les réglages que dans une année en préparation.")
    if target.start <= source.start:
        raise ValueError("L’année à préparer doit venir après celle dont on reprend les réglages.")
    return source, target


def moved(day: date | None, source: YearSpan, target: YearSpan) -> date:
    """The same day of the school year, one or more years later, kept inside the new year. A price in force when the source
    year opened is in force when the new one opens."""
    if day is None or day <= source.start:
        return target.start
    year = day.year + target.start.year - source.start.year
    try:
        later = day.replace(year=year)
    except ValueError:                                   # 29 February
        later = day.replace(year=year, day=28)
    return min(max(later, target.start), target.end)


def price_status(status: str, prices: str) -> str:
    """A price in force stays in force only when the direction said « the same prices »."""
    if prices not in (SAME, TO_CONFIRM):
        raise ValueError("Dites si les prix restent les mêmes ou s’ils vont changer.")
    return "PENDING_OFFICIAL" if status == "ACTIVE" and prices == TO_CONFIRM else status


def kept_in_force(answer: str) -> bool:
    """The rule of the arrivals applies at once only when the direction said « the same rule »."""
    if answer not in (SAME, TO_CONFIRM):
        raise ValueError("Dites si la règle des élèves qui arrivent en cours d’année reste la même ou si elle va changer.")
    return answer == SAME


def left_to_do(carried: Mapping[str, int], prices: str, arrivals_missing: bool = False) -> list[str]:
    """In the order a school does them: the calendar and the teachers are those of the year in progress. Without the rule of the
    arrivals, a monthly fee cannot be worked out for any pupil: it comes before the opening."""
    pedagogy = carried.get(PROGRAMMES, 0) > 0
    return ([PRICES] if carried.get(PRICES) and prices == TO_CONFIRM else []) + ([ARRIVALS] if arrivals_missing else []) + ["ACTIVATE"] + (["CALENDAR", "TEACHERS"] if pedagogy else [])
