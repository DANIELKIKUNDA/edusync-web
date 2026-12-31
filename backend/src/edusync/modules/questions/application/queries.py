"""Answering a question: read the words, check the right, ask the query of the matching screen, word the answer."""
from __future__ import annotations

from collections.abc import Set
from dataclasses import dataclass, replace

from edusync.modules.questions.domain import answer as say
from edusync.modules.questions.domain.answer import Answer
from edusync.modules.questions.domain.guides import find
from edusync.modules.questions.domain.places import find_places
from edusync.modules.questions.domain.period import fee_period, period_of
from edusync.modules.questions.domain.question import Question, SchoolWords, Span, Topic, Unclear, Wanted
from edusync.modules.questions.domain.refusals import (beyond_scope, go_there, no_guide, no_period, no_year, not_allowed, not_clear, not_yours, steps,
                                                        which_pupil)
from edusync.modules.questions.domain.rights import ACCOUNT, BY_CLASS, CALLS, OWN_CALLS, RECOVERY, SCOPE, examples, may_ask
from edusync.modules.questions.domain.understanding import understand
from edusync.modules.questions.domain.words import tokens
from edusync.modules.questions.ports.reads import SchoolReads

CURRENCIES = ("CDF", "USD")


@dataclass(slots=True)
class AskHandler:
    reads: SchoolReads
    permissions: Set[str]

    def ask(self, text: str) -> tuple[Answer, tuple[str, ...]]:
        """The answer, and the questions to propose when there is none."""
        answer, proposed = self._ask(text)
        return say.typeset(answer), proposed

    def _ask(self, text: str) -> tuple[Answer, tuple[str, ...]]:
        school = self._words()
        q = understand(text, school)
        if isinstance(q, Unclear):
            return self._place(q.words) or not_clear(q), examples(self.permissions)
        if q.topic is Topic.GUIDE:
            guide, offered = find(q.guide, self.permissions)
            if guide and guide.right in self.permissions:
                return steps(guide), ()
            if guide is None and len(offered) != 1 and (place := self._place(q.guide)):
                return place, ()
            return no_guide(guide), tuple(f"Comment {g.title[:1].lower()}{g.title[1:]} ?" for g in offered)
        if not may_ask(q.topic, self.permissions):
            return not_allowed(q.topic), examples(self.permissions)
        if self.reads.year() is None:
            return no_year(), ()
        answer = self._answer(q, school)
        return say.with_corrections(answer, q), () if answer.understood else examples(self.permissions)

    def _place(self, words: tuple[str, ...]) -> Answer | None:
        """No figure and no steps for this: the screen whose right bears these words, if there is one."""
        mine, others = find_places(words, self.permissions)
        if mine:
            return go_there(mine, asked_a_number=bool({"combien", "nombre"} & set(words)))
        return not_yours(others[0]) if others else None

    def _words(self) -> SchoolWords:
        rights = [r for r in (BY_CLASS, RECOVERY, CALLS, OWN_CALLS) if r in self.permissions]
        seen = {c.id: c for r in rights for c in self.reads.classes(r)}
        return SchoolWords(tuple(seen.values()), self.reads.fees() if RECOVERY in self.permissions else ())

    def _answer(self, q: Question, school: SchoolWords) -> Answer:
        scope = SCOPE.get(q.topic)
        whole = True
        if scope:
            seen, whole = self.reads.classes(scope), self.reads.whole_school(scope)
            if not set(q.classes) <= set(seen):
                return beyond_scope(q)                       # known through another right: no figure rather than a zero
        if q.topic in (Topic.UNPAID, Topic.IN_ORDER, Topic.PUPIL_ACCOUNT):
            return self._money_due(q, school, whole)
        if q.topic in (Topic.HEADCOUNT, Topic.DEPARTURES):
            return (say.headcount if q.topic is Topic.HEADCOUNT else say.departures)(q, self.reads.headcounts(), whole_school=whole)
        if q.topic is Topic.CLASSES:
            return say.classes(q, seen, whole_school=whole)
        period = period_of(q, self.reads.today(), *self.reads.year())
        if period is None:
            return no_period(q)
        if q.topic is Topic.RECEIVED:
            return say.received(q, self.reads.received(period.start, period.end, q.fee.label if q.fee else None), period)
        if q.topic is Topic.SPENT:
            return say.spent(q, self.reads.spent(period.start, period.end), period)
        report = self.reads.absences(period.start, period.end)
        if not {c.id for c in q.classes} <= {str(c["class_id"]) for c in report["classes"]} and not report.get("closed"):
            return beyond_scope(q)
        return say.absences(q, report, period, whole_school=CALLS in self.permissions and self.reads.whole_school(CALLS))

    def _months(self, pupil) -> Answer | None:
        charges = self.reads.charges(pupil["student_id"])
        return None if charges is None else say.pupil_months(pupil, charges, self.reads.today())

    def _money_due(self, q: Question, school: SchoolWords, whole: bool) -> Answer:
        if q.span is Span.MONTH and q.month is None:
            q = replace(q, month=self.reads.today().month)
        order = None
        if q.month:
            order = fee_period(school.fees, q.fee, q.month)
            if order is None:
                return no_period(q)
        reports = {c: self.reads.due(c, q.fee.id if q.fee else None, order) for c in CURRENCIES if q.currency in (None, c)}
        if q.topic is Topic.PUPIL_ACCOUNT:
            names = tokens(q.name)
            found = [p for p in self.reads.pupils(max(names, key=len)) if set(names) <= set(tokens(p["name"]))]
            if len(found) == 1 and not (q.fee or q.month or q.currency) and ACCOUNT in self.permissions:
                months, owed = self._months(found[0]), say.pupil_account(q, found, reports, period_order=order)
                return owed if months is None else replace(months, sentence=owed.sentence) if q.wanted is Wanted.AMOUNT else months
            return which_pupil(q.name, found) if q.months and len(found) > 1 else say.pupil_account(q, found, reports, period_order=order)
        return (say.unpaid if q.topic is Topic.UNPAID else say.in_order)(q, reports, whole_school=whole, period_order=order)
