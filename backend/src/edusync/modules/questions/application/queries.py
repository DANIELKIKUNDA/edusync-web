"""Answering a question: read the words, check the right, ask the query of the matching screen, word the answer."""
from __future__ import annotations

from collections.abc import Sequence, Set
from dataclasses import dataclass, field, replace
from typing import Any

from edusync.modules.questions.domain import answer as say
from edusync.modules.questions.domain import answer_people as persons
from edusync.modules.questions.domain import answer_rates as rates
from edusync.modules.questions.domain.answer import Answer, Document
from edusync.modules.questions.domain.follow_up import in_conversation
from edusync.modules.questions.domain.guides import Guide, find, following, held
from edusync.modules.questions.domain.places import find_places
from edusync.modules.questions.domain.pocket import pocket
from edusync.modules.questions.domain.kept_figures import kept_figures
from edusync.modules.questions.domain.period import before as before_that
from edusync.modules.questions.domain.period import fee_period, fee_tranche, in_parts, period_of
from edusync.modules.questions.domain.question import Question, SchoolWords, Span, Topic, Unclear, Wanted
from edusync.modules.questions.domain.refusals import (as_question, beyond_scope, go_there, lessons, no_guide, no_period, no_tranche, no_year, not_allowed, not_clear, not_yours, setup, steps,
                                                        which_fee, which_pupil)
from edusync.modules.questions.domain.rights import (ACCOUNT, BY_CLASS, CALLS, EXPORT, HEADCOUNTS, IN_BRIEFING, OWN_CALLS, PUPILS, RECOVERY, SCOPE, STAFF, examples, may_ask,
                                                      next_questions)
from edusync.modules.questions.domain.saying import meant
from edusync.modules.questions.domain.setup_guides import LESSON_OF
from edusync.modules.questions.domain.words import tokens
from edusync.modules.questions.ports.reads import SchoolReads

CURRENCIES = ("CDF", "USD")


@dataclass(slots=True)
class AskHandler:
    reads: SchoolReads
    permissions: Set[str]
    unclear: Unclear | None = field(default=None, init=False)      # why the last question got no answer

    def ask(self, text: str, before: Sequence[str] = (), *, every: bool = False) -> tuple[Answer, tuple[str, ...], bool]:
        """The answer, the questions to propose, and whether this one went on from the questions asked `before`."""
        school = self._words()
        q, goes_on = in_conversation(text, before, school)
        answer, proposed = self._ask(q, school, text)
        self.unclear = q if isinstance(q, Unclear) and not answer.understood else None
        if answer.understood and isinstance(q, Question) and not proposed:
            proposed = next_questions(q.topic, self.permissions, text)
        return say.typeset(answer if every else say.cut(answer)), proposed, goes_on

    def lessons(self) -> tuple[Guide, ...]:
        return held(self.permissions)

    def pocket(self) -> dict[str, Any]:
        """What the device keeps to explain, and to read the figures of its copies, without network."""
        days, year_id = self.reads.year(), self.reads.year_id()
        year = (year_id, *days) if days and year_id else None
        return {**pocket(self.permissions, self._words()), "figures": kept_figures(self.permissions, year=year, classes=self.reads.classes if year else lambda _: (), whole_school=self.reads.whole_school)}

    def roster(self) -> list[dict[str, Any]]:
        """What the device keeps to answer about ages and names without network: no name where the person may not open the list."""
        if not {HEADCOUNTS, BY_CLASS} <= self.permissions or self.reads.year() is None:
            return []
        named_in = self._named_in()
        return [{"enrollment_id": p.enrollment_id, "class_id": p.class_id, "class_label": p.class_label, "gender": p.gender, "born": p.born.isoformat() if p.born else None,
                 "name": p.name if p.class_id in named_in else ""} for p in self.reads.roster()]

    def _named_in(self) -> set[str]:
        return {c.id for c in self.reads.classes(PUPILS)} if PUPILS in self.permissions else set()

    def _ask(self, q: Question | Unclear, school: SchoolWords, text: str) -> tuple[Answer, tuple[str, ...]]:
        if isinstance(q, Unclear):
            offered = meant(text, q, school, self.permissions)
            place = self._place(q.words)
            return place or not_clear(q, offered=bool(offered)), offered if offered and not place else examples(self.permissions)
        if q.topic is Topic.GUIDE:
            guide, offered = find(q.guide, self.permissions)
            if guide and guide.right in self.permissions:
                return steps(guide), tuple(as_question(g) for g in following(guide, self.permissions))
            if guide is None and len(offered) != 1 and (place := self._place(q.guide)):
                return place, ()
            return no_guide(guide), tuple(as_question(g) for g in offered)
        if q.topic is Topic.LEARN:
            return lessons(self.lessons()), ()
        if not may_ask(q.topic, self.permissions):
            return not_allowed(q.topic), examples(self.permissions)
        if q.topic is Topic.SETUP:
            items = self.reads.setup()
            todo = [LESSON_OF.get(code) for code, _, state, _ in items if state in ("TO_COMPLETE", "TO_CONFIRM")]
            return setup(items), tuple(dict.fromkeys(as_question(g) for title in todo for g in self.lessons() if g.title == title))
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
        return SchoolWords(tuple(seen.values()), self.reads.fees() if RECOVERY in self.permissions else (), self.reads.sayings())

    def _briefing(self, school: SchoolWords) -> Answer:
        asked = {Topic.RECEIVED: Question(Topic.RECEIVED, span=Span.MONTH), Topic.UNPAID: Question(Topic.UNPAID, Wanted.AMOUNT), Topic.ABSENCES: Question(Topic.ABSENCES, events=("ABSENT", "LATE")),
                 Topic.DEPARTURES: Question(Topic.DEPARTURES, events=("ABANDON", "TRANSFER")), Topic.STOCK: Question(Topic.STOCK)}
        return say.briefing([(t, self._answer(asked[t], school)) for t in IN_BRIEFING if may_ask(t, self.permissions)], self.reads.today())

    def _answer(self, q: Question, school: SchoolWords) -> Answer:
        if q.topic is Topic.BRIEFING:
            return self._briefing(school)
        if q.topic is Topic.STAFF:
            return say.staff(q, self.reads.staff(), whole_school=self.reads.whole_school(STAFF))
        if q.topic is Topic.STOCK:
            return say.stock(*self.reads.low_stock())
        scope = SCOPE.get(q.topic)
        whole = True
        if scope:
            seen, whole = self.reads.classes(scope), self.reads.whole_school(scope)
            if not set(q.classes) <= set(seen):
                return beyond_scope(q)                       # known through another right: no figure rather than a zero
        if q.topic in (Topic.UNPAID, Topic.IN_ORDER, Topic.RECOVERY, Topic.PUPIL_ACCOUNT):
            return self._money_due(q, school, whole)
        if q.topic is Topic.ENROLLED or (q.topic is Topic.HEADCOUNT and (q.month or q.span is Span.LAST_MONTH)):
            period = period_of(q, self.reads.today(), *self.reads.year())
            return no_period(q) if period is None else say.headcount_then(q, self.reads.headcounts_then(period.start, period.end), period, whole_school=whole)
        if q.topic is Topic.OPTIONS:
            return persons.options(q, seen, self.reads.roster(), whole_school=whole)
        if q.topic is Topic.HEADCOUNT and (by_person := self._one_by_one(q, whole)):
            return by_person
        if q.topic is Topic.DEPARTURES and q.wanted is Wanted.RATE:
            return rates.departures(q, self.reads.headcounts(), whole_school=whole)
        if q.topic in (Topic.HEADCOUNT, Topic.DEPARTURES):
            return (say.headcount if q.topic is Topic.HEADCOUNT else say.departures)(q, self.reads.headcounts(), whole_school=whole)
        if q.topic is Topic.CLASSES:
            return say.classes(q, seen, whole_school=whole)
        period = period_of(q, self.reads.today(), *self.reads.year())
        if period is None:
            return no_period(q)
        if q.topic is Topic.RECEIVED:
            fee, past = q.fee.label if q.fee else None, before_that(q, period, self.reads.today(), self.reads.year()[0])
            then = self.reads.received(past.start, past.end, fee) if past else None
            return say.received(q, self.reads.received(period.start, period.end, fee), period, then=then, past=past, by_fee=() if fee else self.reads.received_by_fee(period.start, period.end))
        if q.topic is Topic.SPENT:
            past = before_that(q, period, self.reads.today(), self.reads.year()[0])
            return say.spent(q, self.reads.spent(period.start, period.end), period, then=self.reads.spent(past.start, past.end) if past else None, past=past)
        report = self.reads.absences(period.start, period.end)
        if not {c.id for c in q.classes} <= {str(c["class_id"]) for c in report["classes"]} and not report.get("closed"):
            return beyond_scope(q)
        if q.wanted is Wanted.RATE:
            return rates.attendance(q, report, period, whole_school=CALLS in self.permissions and self.reads.whole_school(CALLS))
        return say.absences(q, report, period, whole_school=CALLS in self.permissions and self.reads.whole_school(CALLS))

    def _one_by_one(self, q: Question, whole: bool) -> Answer | None:
        """The questions the counts of the classes do not answer: an age, a share, the names of a class."""
        today = self.reads.today()
        if q.wanted is Wanted.RATE:
            return persons.share(q, self.reads.roster(), today, whole_school=whole)
        named_in = self._named_in()
        if q.wanted is Wanted.AGE:
            return persons.ages(q, self.reads.roster(), today, whole_school=whole, named_in=named_in)
        if q.ages or (q.wanted is Wanted.LIST and q.classes and not q.rank and {c.id for c in q.classes} <= named_in):
            return persons.people(q, self.reads.roster(), today, whole_school=whole, named_in=named_in)
        return None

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
        if q.tranche:
            parts = in_parts(school.fees)
            if q.fee is None and len(parts) != 1:
                return which_fee(parts, q.tranche)
            q = replace(q, fee=q.fee or parts[0])
            order = fee_tranche(q.fee, q.tranche)
            if order is None:
                return no_tranche(q)
        reports = {c: self.reads.due(c, q.fee.id if q.fee else None, order) for c in CURRENCIES if q.currency in (None, c)}
        if q.topic is Topic.PUPIL_ACCOUNT:
            names = tokens(q.name)
            found = [p for p in self.reads.pupils(max(names, key=len)) if set(names) <= set(tokens(p["name"]))]
            if len(found) == 1 and not (q.fee or q.month or q.currency) and ACCOUNT in self.permissions:
                months, owed = self._months(found[0]), say.pupil_account(q, found, reports, period_order=order)
                return owed if months is None else replace(months, sentence=owed.sentence) if q.wanted is Wanted.AMOUNT else months
            return which_pupil(q.name, found) if q.months and len(found) > 1 else say.pupil_account(q, found, reports, period_order=order)
        if q.topic is Topic.RECOVERY:
            return rates.recovery(q, reports, whole_school=whole, period_order=order)
        if q.topic is Topic.IN_ORDER:
            return say.in_order(q, reports, whole_school=whole, period_order=order)
        if q.gender or q.ages:
            return persons.unpaid_among(q, reports, self.reads.roster(), self.reads.today(), whole_school=whole, period_order=order)
        answer = say.unpaid(q, reports, whole_school=whole, period_order=order)
        if q.classes or q.rank or EXPORT not in self.permissions:
            return answer                                    # the document has every class: it is offered only for the same list
        owing = [c for c, r in reports.items() if r["unpaid"]]
        return replace(answer, documents=tuple(Document("UNPAID_PDF", f"Télécharger la liste{f' ({say.CURRENCY_SAID[c]})' if len(owing) > 1 else ''}", c, q.fee.id if q.fee else None, order) for c in owing))
