"""Who may ask what: the very rights of the screens that show the same figures."""
from __future__ import annotations

from collections.abc import Set

from edusync.modules.questions.domain.question import Topic

RECOVERY, UNPAID_LIST, CASH = "finance.recovery.monthly.read", "finance.recovery.tab.unpaid", "finance.cash.other.read"
HEADCOUNTS, BY_CLASS, PUPILS = "headcounts.read", "headcounts.by_class.read", "students.read"
ACCOUNT = "students.account.read"
CALLS, OWN_CALLS = "pedagogy.attendance.read", "pedagogy.attendance.take"

NEEDED: dict[Topic, tuple[str, ...]] = {
    Topic.UNPAID: (RECOVERY, UNPAID_LIST), Topic.IN_ORDER: (RECOVERY, UNPAID_LIST), Topic.PUPIL_ACCOUNT: (RECOVERY, UNPAID_LIST, PUPILS),
    Topic.RECEIVED: (RECOVERY, CASH), Topic.SPENT: (RECOVERY, CASH),
    Topic.HEADCOUNT: (HEADCOUNTS, BY_CLASS), Topic.CLASSES: (HEADCOUNTS, BY_CLASS), Topic.DEPARTURES: (HEADCOUNTS, BY_CLASS)}
# the right whose scope (whole school, section, class) limits the answer
SCOPE: dict[Topic, str] = {Topic.UNPAID: RECOVERY, Topic.IN_ORDER: RECOVERY, Topic.PUPIL_ACCOUNT: RECOVERY, Topic.HEADCOUNT: BY_CLASS, Topic.CLASSES: BY_CLASS, Topic.DEPARTURES: BY_CLASS}


def may_ask(topic: Topic, permissions: Set[str]) -> bool:
    if topic is Topic.ABSENCES:
        return bool(permissions & {CALLS, OWN_CALLS})
    return set(NEEDED.get(topic, ())) <= permissions


EXAMPLES: tuple[tuple[Topic, str], ...] = (
    (Topic.UNPAID, "Combien d’élèves n’ont pas payé septembre ?"), (Topic.UNPAID, "Combien reste-t-il à payer ?"), (Topic.RECEIVED, "Combien est entré aujourd’hui ?"),
    (Topic.ABSENCES, "Qui est absent aujourd’hui ?"), (Topic.HEADCOUNT, "Combien de filles avons-nous ?"), (Topic.DEPARTURES, "Combien d’abandons cette année ?"),
    (Topic.IN_ORDER, "Combien d’élèves sont en ordre ?"), (Topic.SPENT, "Combien avons-nous dépensé aujourd’hui ?"))


def examples(permissions: Set[str]) -> tuple[str, ...]:
    return tuple(text for topic, text in EXAMPLES if may_ask(topic, permissions))
