"""Who may ask what: the very rights of the screens that show the same figures."""
from __future__ import annotations

from collections.abc import Set

from edusync.modules.questions.domain.question import Topic

RECOVERY, UNPAID_LIST, CASH = "finance.recovery.monthly.read", "finance.recovery.tab.unpaid", "finance.cash.other.read"
HEADCOUNTS, BY_CLASS, PUPILS = "headcounts.read", "headcounts.by_class.read", "students.read"
ACCOUNT = "students.account.read"
SETUP = "settings.school_identity.read"
STAFF, LOW_STOCK, EXPORT = "personnel.read", "inventory.stock.low_alerts.read", "finance.views.vf01.export"
CALLS, OWN_CALLS = "pedagogy.attendance.read", "pedagogy.attendance.take"

NEEDED: dict[Topic, tuple[str, ...]] = {
    Topic.UNPAID: (RECOVERY, UNPAID_LIST), Topic.IN_ORDER: (RECOVERY, UNPAID_LIST), Topic.RECOVERY: (RECOVERY, UNPAID_LIST), Topic.PUPIL_ACCOUNT: (RECOVERY, UNPAID_LIST, PUPILS),
    Topic.RECEIVED: (RECOVERY, CASH), Topic.SPENT: (RECOVERY, CASH),
    Topic.HEADCOUNT: (HEADCOUNTS, BY_CLASS), Topic.CLASSES: (HEADCOUNTS, BY_CLASS), Topic.OPTIONS: (HEADCOUNTS, BY_CLASS), Topic.ENROLLED: (HEADCOUNTS, BY_CLASS), Topic.DEPARTURES: (HEADCOUNTS, BY_CLASS),
    Topic.STAFF: (STAFF,), Topic.STOCK: (LOW_STOCK,), Topic.SETUP: (SETUP,)}
IN_BRIEFING = (Topic.RECEIVED, Topic.UNPAID, Topic.ABSENCES, Topic.DEPARTURES, Topic.STOCK)
# the right whose scope (whole school, section, class) limits the answer
SCOPE: dict[Topic, str] = {Topic.UNPAID: RECOVERY, Topic.IN_ORDER: RECOVERY, Topic.RECOVERY: RECOVERY, Topic.PUPIL_ACCOUNT: RECOVERY, Topic.HEADCOUNT: BY_CLASS, Topic.CLASSES: BY_CLASS, Topic.OPTIONS: BY_CLASS, Topic.ENROLLED: BY_CLASS, Topic.DEPARTURES: BY_CLASS}


def may_ask(topic: Topic, permissions: Set[str]) -> bool:
    if topic is Topic.LEARN:
        return True                              # each person has the lessons of their own rights
    if topic is Topic.BRIEFING:
        return any(may_ask(t, permissions) for t in IN_BRIEFING)
    if topic is Topic.ABSENCES:
        return bool(permissions & {CALLS, OWN_CALLS})
    return set(NEEDED.get(topic, ())) <= permissions


EXAMPLES: tuple[tuple[Topic, str], ...] = (
    (Topic.BRIEFING, "Fais le point"), (Topic.LEARN, "Apprends-moi à utiliser EduSync"),    (Topic.UNPAID, "Combien d’élèves n’ont pas payé septembre ?"), (Topic.UNPAID, "Combien reste-t-il à payer ?"), (Topic.RECEIVED, "Combien est entré aujourd’hui ?"),
    (Topic.ABSENCES, "Qui est absent aujourd’hui ?"), (Topic.HEADCOUNT, "Combien de filles avons-nous ?"), (Topic.DEPARTURES, "Combien d’abandons cette année ?"),
    (Topic.RECOVERY, "Quel est le taux de recouvrement ?"), (Topic.HEADCOUNT, "Quels élèves ont plus de 15 ans ?"), (Topic.IN_ORDER, "Combien d’élèves sont en ordre ?"), (Topic.SPENT, "Combien avons-nous dépensé aujourd’hui ?"),
    (Topic.OPTIONS, "Quelles options avons-nous ?"), (Topic.STAFF, "Combien d’enseignants avons-nous ?"), (Topic.STOCK, "Quels stocks sont faibles ?"))
# What one asks next. « Et… » goes on from the question before.
NEXT: dict[Topic, tuple[tuple[Topic, str], ...]] = {
    Topic.UNPAID: ((Topic.UNPAID, "Quelle classe doit le plus ?"), (Topic.UNPAID, "Qui doit le plus ?"), (Topic.RECEIVED, "Combien est entré ce mois ?")),
    Topic.IN_ORDER: ((Topic.UNPAID, "Qui n’a pas payé ?"), (Topic.RECOVERY, "Quel est le taux de recouvrement ?")),
    Topic.RECOVERY: ((Topic.UNPAID, "Qui n’a pas payé ?"), (Topic.UNPAID, "Quelle classe doit le plus ?"), (Topic.RECEIVED, "Combien est entré ce mois ?")),
    Topic.OPTIONS: ((Topic.HEADCOUNT, "Combien d’élèves avons-nous ?"), (Topic.CLASSES, "Combien de classes ?")),
    Topic.RECEIVED: ((Topic.RECEIVED, "Et cette semaine ?"), (Topic.RECEIVED, "Et le mois passé ?"), (Topic.SPENT, "Combien avons-nous dépensé ce mois ?")),
    Topic.SPENT: ((Topic.SPENT, "Et le mois passé ?"), (Topic.RECEIVED, "Combien est entré ce mois ?")),
    Topic.HEADCOUNT: ((Topic.HEADCOUNT, "Et les filles ?"), (Topic.ENROLLED, "Combien d’élèves inscrits ce mois ?"), (Topic.HEADCOUNT, "Quelle classe a le plus d’élèves ?"), (Topic.DEPARTURES, "Combien d’abandons cette année ?")),
    Topic.ENROLLED: ((Topic.ENROLLED, "Et le mois passé ?"), (Topic.HEADCOUNT, "Combien d’élèves avons-nous ?")),
    Topic.ABSENCES: ((Topic.ABSENCES, "Et hier ?"), (Topic.ABSENCES, "Et cette semaine ?")),
    Topic.BRIEFING: ((Topic.UNPAID, "Quelle classe doit le plus ?"), (Topic.RECEIVED, "Combien est entré ce mois ?"), (Topic.ABSENCES, "Qui est absent aujourd’hui ?"))}


def next_questions(topic: Topic, permissions: Set[str], asked: str) -> tuple[str, ...]:
    return tuple(text for t, text in NEXT.get(topic, ()) if may_ask(t, permissions) and text != asked)


def examples(permissions: Set[str]) -> tuple[str, ...]:
    return tuple(text for topic, text in EXAMPLES if may_ask(topic, permissions))
