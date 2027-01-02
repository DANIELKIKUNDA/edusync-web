"""A question understood: what it is about and what it is limited to. Nothing here answers it."""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum

from edusync.modules.questions.domain.phrasing import Saying
from edusync.modules.questions.domain.who import Ages


class Topic(StrEnum):
    UNPAID = "UNPAID"            # who has not paid, how much is left
    IN_ORDER = "IN_ORDER"
    RECOVERY = "RECOVERY"        # how much of the money expected has come in
    RECEIVED = "RECEIVED"        # what came into the cash desks
    SPENT = "SPENT"
    HEADCOUNT = "HEADCOUNT"
    ENROLLED = "ENROLLED"        # enrolled between two days
    CLASSES = "CLASSES"
    OPTIONS = "OPTIONS"
    DEPARTURES = "DEPARTURES"
    ABSENCES = "ABSENCES"
    PUPIL_ACCOUNT = "PUPIL_ACCOUNT"
    STAFF = "STAFF"
    STOCK = "STOCK"              # what is running out
    BRIEFING = "BRIEFING"        # « Fais le point »
    LEARN = "LEARN"              # « Apprends-moi »
    SETUP = "SETUP"              # what the school still has to set
    GUIDE = "GUIDE"


class Wanted(StrEnum):
    NUMBER = "NUMBER"
    AMOUNT = "AMOUNT"
    LIST = "LIST"
    RATE = "RATE"                # « quel pourcentage »
    AGE = "AGE"                  # the age of the pupils, not their number


class Span(StrEnum):
    TODAY = "TODAY"
    YESTERDAY = "YESTERDAY"
    WEEK = "WEEK"
    MONTH = "MONTH"
    YEAR = "YEAR"
    LAST_WEEK = "LAST_WEEK"
    LAST_MONTH = "LAST_MONTH"


@dataclass(frozen=True, slots=True)
class SchoolClass:
    id: str
    label: str
    section_code: str
    section_label: str
    option: str = ""
    option_code: str = ""


@dataclass(frozen=True, slots=True)
class Fee:
    id: str
    label: str
    periods: tuple[tuple[int, str], ...] = ()    # (order, « Septembre »)


@dataclass(frozen=True, slots=True)
class SchoolWords:
    """What this school calls its own classes and fees: only what the person who asks may see."""
    classes: tuple[SchoolClass, ...] = ()
    fees: tuple[Fee, ...] = ()
    taught: tuple[Saying, ...] = ()              # what the platform taught, the same for every school


@dataclass(frozen=True, slots=True)
class Question:
    topic: Topic
    wanted: Wanted = Wanted.NUMBER
    classes: tuple[SchoolClass, ...] = ()        # empty: every class the person may see
    place: str = ""                              # « 7e », « primaire »: how the person called them
    month: int | None = None
    fee: Fee | None = None
    span: Span | None = None
    gender: str | None = None
    ages: Ages | None = None
    tranche: int | None = None                   # the first, second… part of a fee
    events: tuple[str, ...] = ()
    currency: str | None = None
    name: str = ""                               # the pupil the question is about
    months: bool = False                         # « combien de mois a-t-il payé ? »
    rank: str | None = None                      # « le plus »: CLASS | PUPIL
    staff: str | None = None                     # ENSEIGNANT | ADMINISTRATIF | OUVRIER
    guide: tuple[str, ...] = ()                  # words of a « Comment… ? »
    corrected: tuple[tuple[str, str], ...] = field(default=())     # (typed, read)


@dataclass(frozen=True, slots=True)
class Unclear:
    """The question is not understood: said so, with the words that stopped it. A figure is never guessed."""
    unknown: tuple[str, ...] = ()
    reason: str = "TOPIC"                        # TOPIC | WORDS | CLASS | FILTER
    words: tuple[str, ...] = field(default=(), compare=False)      # the whole question: it may be about a screen
