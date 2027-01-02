"""Answering a question about several schools: read the words, check what the policy opens, add the schools up."""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass

from edusync.modules.questions.domain import answer_network as say
from edusync.modules.questions.domain.answer import TOPIC_LABEL, Answer, typeset, with_corrections
from edusync.modules.questions.domain.network import NetworkQuestion, School, understand_network
from edusync.modules.questions.domain.question import SchoolWords, Topic, Unclear, Wanted
from edusync.modules.questions.domain.refusals import not_clear
from edusync.modules.questions.ports.network import Count, NetworkReads

MOVEMENTS, MONEY = "MOVEMENTS", "MONEY"
NEEDS = {Topic.DEPARTURES: MOVEMENTS, Topic.RECOVERY: MONEY, Topic.RECEIVED: MONEY}
EXAMPLES: tuple[tuple[str | None, str], ...] = (
    (None, "Combien d’élèves avons-nous ?"), (None, "Combien d’élèves ont moins de 10 ans ?"), (None, "Combien de filles au primaire ?"), (None, "Quelles options sont organisées ?"),
    (None, "Quelle école a le plus d’élèves ?"), (MOVEMENTS, "Quelle école a le plus d’abandons ?"), (MONEY, "Quel est le taux de recouvrement ?"), (MONEY, "Combien est entré aujourd’hui ?"))


@dataclass(slots=True)
class AskNetworkHandler:
    reads: NetworkReads

    def examples(self) -> tuple[str, ...]:
        return tuple(text for need, text in EXAMPLES if need is None or self.reads.sees(need))

    def ask(self, text: str) -> tuple[Answer, tuple[str, ...]]:
        schools = tuple(self.reads.schools())
        if not schools:
            return Answer("Aucune école n’est encore rattachée.", understood=False), ()
        q = understand_network(text, schools, SchoolWords(taught=self.reads.sayings()))
        if isinstance(q, Unclear):
            return typeset(not_clear(q)), self.examples()
        if q.question.topic in NEEDS and not self.reads.sees(NEEDS[q.question.topic]):
            return Answer(f"Votre organisation ne suit pas ceci : {TOPIC_LABEL[q.question.topic]}.", understood=False), self.examples()
        if q.question.topic not in say.CAN:
            return Answer(f"Je ne sais pas encore répondre à ceci pour plusieurs écoles : {TOPIC_LABEL[q.question.topic]}. Posez la question dans l’école." if q.question.topic in TOPIC_LABEL
                          else "Je ne sais pas encore répondre à ceci pour plusieurs écoles.", understood=False), self.examples()
        if refused := say.beyond(q):
            return typeset(not_clear(Unclear(refused, "FILTER"))), self.examples()
        return typeset(with_corrections(self._answer(q), q.question)), tuple(e for e in self.examples() if e != text)[:4]

    # -------------------------------------------------------------------------------------------------------------------- figures
    def _kept(self, q: NetworkQuestion, school: School) -> list[Count]:
        asked = {c.id for c in q.question.classes}
        if q.narrowed and not asked:
            return []
        return [c for c in self.reads.counts(school.id) if not asked or c.group in asked]

    def _answer(self, q: NetworkQuestion) -> Answer:
        topic, missing = q.question.topic, tuple(self.reads.missing())
        if q.about == "SCHOOLS":
            found = [s for s in q.schools if not q.narrowed or self._kept(q, s)]
            return say.schools(q, found, missing)
        if topic in (Topic.RECOVERY, Topic.RECEIVED):
            dues = self.reads.dues([s.id for s in q.schools])
            return (say.recovery if topic is Topic.RECOVERY else say.received)(q, dues, sum(1 for s in q.schools if s.id not in dues))
        if topic is Topic.HEADCOUNT and (q.question.ages or q.question.wanted is Wanted.AGE):
            return self._by_age(q, missing)
        counts = {s.id: self._kept(q, s) for s in q.schools}
        if topic is Topic.HEADCOUNT:
            pick = {"F": "girls", "M": "boys"}.get(q.question.gender or "", "total")
            total = lambda s, k: sum(getattr(c, k) for c in counts[s.id])                                          # noqa: E731
            return say.headcount(q, [(s, total(s, pick), total(s, "total")) for s in q.schools], sum(total(s, "girls") for s in q.schools), sum(total(s, "boys") for s in q.schools), missing)
        if topic is Topic.DEPARTURES:
            return say.departures(q, [(s, *(sum(getattr(c, k) for c in counts[s.id]) for k in ("abandoned", "transferred", "enrolled"))) for s in q.schools], missing)
        if topic is Topic.CLASSES:
            return say.classes(q, [(s, sum(c.rooms for c in counts[s.id]), 0) for s in q.schools], missing)
        names = {g.id: g.option for s in q.schools for g in s.groups}
        out: dict[str, tuple[int, int]] = {}
        for s in q.schools:
            mine = Counter()
            for c in counts[s.id]:
                if names.get(c.group):
                    mine[names[c.group]] += c.total
            for name, n in mine.items():
                out[name] = (out.get(name, (0, 0))[0] + 1, out.get(name, (0, 0))[1] + n)
        return say.options(q, out, missing)

    def _by_age(self, q: NetworkQuestion, missing: tuple[tuple[str, str], ...]) -> Answer:
        asked, groups = q.question, {c.id for c in q.question.classes}
        read = self.reads.ages([s.id for s in q.schools])
        of = {s.id: [a for a in read.get(s.id, ()) if (not groups or a.group in groups) and (not asked.gender or a.gender == asked.gender)] for s in q.schools}
        without = sum(a.pupils for v in of.values() for a in v if a.age is None)
        if asked.wanted is Wanted.AGE:
            counted: Counter[int] = Counter()
            for v in of.values():
                for a in v:
                    if a.age is not None:
                        counted[a.age] += a.pupils
            return say.ages(q, counted, without, missing)
        fits = {i: [a for a in v if asked.ages.has(a.age)] for i, v in of.items()}
        lines = [(s, sum(a.pupils for a in fits[s.id]), sum(a.pupils for a in read.get(s.id, ()) if not groups or a.group in groups)) for s in q.schools]
        by = lambda g: sum(a.pupils for v in fits.values() for a in v if a.gender == g)                            # noqa: E731
        return say.headcount(q, lines, by("F"), by("M"), missing, without)
