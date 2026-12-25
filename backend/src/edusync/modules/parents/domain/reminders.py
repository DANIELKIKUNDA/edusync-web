"""The fees reminders EduSync sends by itself (owner, 2026-12-25). Pure.

In RDC a month is paid once consumed; from a day of the next month (often the 5th) the pupils who have not paid are sent home.
Three evenings a month, never more: the month to pay, « bientôt », and the eve of the day the school checks. The dates follow
the school's calendar: nothing on a holiday, and the eve is the eve of a real school day.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

from edusync.modules.attendance.domain.school_days import SchoolDays
from edusync.modules.parents.domain.money import ZERO, Charge
from edusync.modules.parents.domain.notices import MONTHS, Words, day_text, money

MONTH, SOON, EVE = "MONTH", "SOON", "EVE"
FROM_HOUR, UNTIL_HOUR = 17, 21                     # in the evening, when the parents are home; never at night
SOON_BEFORE = timedelta(days=3)


@dataclass(frozen=True, slots=True)
class Rhythm:
    on: bool = False                               # nothing leaves before the school says so
    reminder_day: int = 25
    stop_day: int = 5
    turns_away: bool = True                        # the school sends home who has not paid

    def checked(self) -> Rhythm:
        if not 10 <= self.reminder_day <= 28:
            raise ValueError("Le premier rappel part entre le 10 et le 28 du mois.")
        if not 1 <= self.stop_day <= 20:
            raise ValueError("Le jour du contrôle est entre le 1er et le 20 du mois.")
        return self


@dataclass(frozen=True, slots=True)
class Step:
    code: str
    on: date                                       # the evening it leaves
    stop: date | None                              # the school day of the check


@dataclass(frozen=True, slots=True)
class Family:
    """What the school already knows of the payer."""
    by_salary: bool = False
    promised_on: date | None = None
    arranged: bool = False                         # disputes, or follows a payment plan


def _month(first: date, step: int) -> date:
    n = first.year * 12 + first.month - 1 + step
    return date(n // 12, n % 12 + 1, 1)


def steps_of(rhythm: Rhythm, days: SchoolDays, month: date) -> list[Step]:
    """The three evenings about one consumed month."""
    month = month.replace(day=1)
    following = _month(month, 1)
    wanted = following.replace(day=rhythm.stop_day)
    stop = wanted if days.closed(wanted) is None else days.next_open(wanted)
    first = month.replace(day=rhythm.reminder_day)
    while days.closed(first) and first > month:    # before the holidays rather than on Christmas day
        first -= timedelta(days=1)
    out = [] if days.closed(first) else [Step(MONTH, first, stop)]
    if stop and stop < _month(following, 1):       # a check put off to another month has its own reminders
        if stop - SOON_BEFORE > first:
            out.append(Step(SOON, stop - SOON_BEFORE, stop))
        if rhythm.turns_away:
            out.append(Step(EVE, stop - timedelta(days=1), stop))
    return out


def upcoming(rhythm: Rhythm, days: SchoolDays, today: date, how_many: int = 3) -> list[tuple[date, Step]]:
    """(month, step) from today on."""
    found = [(m, s) for m in (_month(today, n) for n in range(-1, 5)) for s in steps_of(rhythm, days, m) if s.on >= today]
    return sorted(found, key=lambda x: x[1].on)[:how_many]


def tonight(rhythm: Rhythm, days: SchoolDays, today: date) -> tuple[date, Step] | None:
    return next(((m, s) for m, s in upcoming(rhythm, days, today, 1) if s.on == today), None) if rhythm.on else None


def to_pay(charges: list[Charge], step: Step, month: date) -> list[Charge]:
    """First evening: the running month too. Afterwards: only the months that will be over on the day of the check."""
    last = _month(month, 1)
    return [c for c in charges if c.left > ZERO and (c.due_date < last if c.due_date else step.code == MONTH)]


def disturb(family: Family, step: Step, today: date) -> bool:
    if family.by_salary or (family.promised_on and family.promised_on >= today):
        return False
    return not (family.arranged and step.code == EVE)      # who has an arrangement with the school is never told to stay home


def words(child: str, owed: list[Charge], step: Step, rhythm: Rhythm) -> Words:
    total: dict[str, Decimal] = {}
    for c in owed:
        total[c.currency] = total.get(c.currency, ZERO) + c.left
    what = ", ".join(f"{c.label[:40]} ({money(c.left, c.currency)})" for c in owed[:6]) + (f" et {len(owed) - 6} autres frais" if len(owed) > 6 else "")
    sums = " et ".join(money(a, c) for c, a in sorted(total.items()))
    owes = f"Pour {child}, il reste à payer {sums} : {what}." if len(owed) > 1 else f"Pour {child}, il reste à payer : {what}."
    paid = "Si vous venez de payer, merci, ne tenez pas compte de ce rappel."
    if step.code == EVE and step.stop:
        return Words(f"À régler avant demain, {day_text(step.stop)}", f"{owes} Demain, l’école contrôle les paiements. Si vous n’avez pas encore payé, merci de garder l’enfant à la maison "
                     f"ou de passer d’abord à l’école pour régulariser, afin qu’il puisse suivre les cours. {paid}")
    when = f"avant le {day_text(step.stop)}" if step.stop else "dès que possible"
    if step.code == SOON:
        return Words("Rappel des frais de l’école", f"{owes} Merci de passer à la caisse {when}, pour que l’enfant suive les cours normalement. {paid}")
    return Words("Frais du mois à payer", f"Bonjour. {owes} Merci de passer à la caisse {when}. {paid}")


def example(step: Step, month: date, rhythm: Rhythm) -> Words:
    """What the school reads before switching on."""
    label = MONTHS[month.month - 1].capitalize()
    return words("Moïse KALENGA", [Charge(label, "CDF", Decimal(45000), ZERO, month)], step, rhythm)
