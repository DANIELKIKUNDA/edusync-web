"""From the words typed to a question. Every word must be explained: one that is not stops the engine, because a filter
silently forgotten (« les élèves du transport ») would give a true figure for another question."""
from __future__ import annotations

from dataclasses import dataclass, field, replace

from edusync.modules.questions.domain.options import named_together, options_out
from edusync.modules.questions.domain.phrasing import as_taught, reworded
from edusync.modules.questions.domain.question import Fee, Question, SchoolClass, SchoolWords, Span, Topic, Unclear, Wanted
from edusync.modules.questions.domain.vocabulary import CURRENCIES, IDEA_OF, LEARNING, MONTHS, SILENT, STOPPING, Idea
from edusync.modules.questions.domain.who import Ages, ages_out
from edusync.modules.questions.domain.words import nearest, tokens, without_elision

SECTIONS = {"maternelle": "MATERNELLE", "primaire": "PRIMAIRE", "secondaire": "SECONDAIRE"}
SPANS = {"aujourd": Span.TODAY, "aujourdhui": Span.TODAY, "hui": Span.TODAY, "hier": Span.YESTERDAY, "rentree": Span.YEAR,
          "semaine": Span.WEEK, "annee": Span.YEAR, "jour": Span.TODAY}
_KNOWN = tuple(dict.fromkeys((*IDEA_OF, *MONTHS, *SECTIONS, *CURRENCIES, *SPANS)))
TRANCHES = {"premiere": 1, "premier": 1, "1e": 1, "deuxieme": 2, "seconde": 2, "2e": 2, "troisieme": 3, "3e": 3, "quatrieme": 4, "4e": 4, "1": 1, "2": 2, "3": 3, "4": 4}
PARTS = frozenset({"tranche", "tranches", "versement", "echeance"})
_NO_OPTION = frozenset((*_KNOWN, *SILENT, *STOPPING, *PARTS, "comment"))
# What each topic can be limited to. A limit it cannot honour is refused aloud, never dropped.
CAN: dict[Topic, frozenset[str]] = {
    Topic.UNPAID: frozenset({"classes", "month", "fee", "tranche", "currency", "gender", "ages", "MONTH", "YEAR"}),
    Topic.IN_ORDER: frozenset({"classes", "month", "fee", "tranche", "currency", "MONTH", "YEAR"}),
    Topic.RECOVERY: frozenset({"classes", "month", "fee", "tranche", "currency", "TODAY", "MONTH", "YEAR"}),
    Topic.PUPIL_ACCOUNT: frozenset({"month", "fee", "currency", "TODAY", "MONTH", "YEAR"}),
    Topic.RECEIVED: frozenset({"month", "fee", "currency", "TODAY", "YESTERDAY", "WEEK", "MONTH", "YEAR", "LAST_WEEK", "LAST_MONTH"}),
    Topic.SPENT: frozenset({"month", "currency", "TODAY", "YESTERDAY", "WEEK", "MONTH", "LAST_WEEK", "LAST_MONTH"}),
    Topic.HEADCOUNT: frozenset({"classes", "gender", "ages", "month", "TODAY", "MONTH", "YEAR", "LAST_MONTH"}),
    Topic.ENROLLED: frozenset({"classes", "gender", "month", "TODAY", "YESTERDAY", "WEEK", "MONTH", "LAST_WEEK", "LAST_MONTH"}),
    Topic.CLASSES: frozenset({"classes", "TODAY", "YEAR"}),
    Topic.OPTIONS: frozenset({"classes", "TODAY", "YEAR"}),
    Topic.DEPARTURES: frozenset({"classes", "gender", "YEAR"}),
    Topic.ABSENCES: frozenset({"classes", "month", "TODAY", "YESTERDAY", "WEEK", "MONTH", "LAST_WEEK", "LAST_MONTH"}),
    Topic.STAFF: frozenset({"TODAY", "YEAR"}),
    Topic.STOCK: frozenset({"TODAY"}),
    Topic.BRIEFING: frozenset({"TODAY"}),
}
LIMIT_SAID = {"gender": "filles / garçons", "ages": "l’âge", "tranche": "une tranche", "classes": "une classe", "month": "un mois", "fee": "un frais", "currency": "une monnaie", "TODAY": "aujourd’hui",
               "YESTERDAY": "hier", "WEEK": "la semaine", "MONTH": "le mois", "YEAR": "l’année",
               "LAST_WEEK": "la semaine passée", "LAST_MONTH": "le mois passé"}
_LAST = {"mois": Span.LAST_MONTH, "semaine": Span.LAST_WEEK}
# Whole sentences whose words say little one by one: the words that make them, and what they ask.
PHRASES = ((frozenset({"reste", "faire"}), Topic.SETUP), (frozenset({"mise", "service"}), Topic.SETUP), (frozenset({"ecole", "prete"}), Topic.SETUP), (frozenset({"parametrer", "ecole"}), Topic.SETUP),
            (frozenset({"configurer", "ecole"}), Topic.SETUP), (frozenset({"dois", "faire"}), Topic.BRIEFING), (frozenset({"va", "ecole"}), Topic.BRIEFING), (frozenset({"puis", "faire"}), Topic.LEARN), (frozenset({"peux", "faire"}), Topic.LEARN), (frozenset({"sais", "faire"}), Topic.LEARN),
            (frozenset({"aide"}), Topic.LEARN), (frozenset({"aider"}), Topic.LEARN))
ABOUT_US = frozenset({"comment", "edusync", "application", "logiciel", "systeme", "interface", "aujourd", "hui", "montre", "montrer", "voir", "donne", "ecole", "qui"})


@dataclass(slots=True)
class _Reading:
    ideas: set[Idea] = field(default_factory=set)
    month: int | None = None
    sections: set[str] = field(default_factory=set)
    options: tuple[str, ...] = ()
    ages: Ages | None = None
    tranche: int | None = None
    currency: str | None = None
    span: Span | None = None
    fee: Fee | None = None
    classes: tuple[SchoolClass, ...] = ()
    place: str = ""
    unknown: list[str] = field(default_factory=list)
    corrected: list[tuple[str, str]] = field(default_factory=list)
    no_such_class: str = ""
    stopped: bool = False                        # a word that no name can explain
    months: bool = False                         # « combien de mois », « quels mois »: never this month
    one_pupil: bool = False                      # « l’élève Kabongo », in the singular
    money_first: bool = False                    # « combien d’argent les élèves doivent »: the money, not the pupils


def understand(text: str, school: SchoolWords) -> Question | Unclear:
    words = as_taught(tokens(text), school.taught)
    said = reworded(words)
    content = {w for w in words if w not in SILENT}
    for phrase, topic in PHRASES:
        if phrase <= set(words) and content <= phrase | ABOUT_US:
            return Question(topic, Wanted.LIST)
    if content & LEARNING:
        # « faire » says little alone, but « faire l’appel » is a lesson: the small words go with the others
        rest = tuple(w for w in words if w not in LEARNING | ABOUT_US)
        return Question(Topic.GUIDE, Wanted.LIST, guide=rest) if content - LEARNING - ABOUT_US else Question(Topic.LEARN, Wanted.LIST)
    if ("comment" in words and "comment" in said) or (said and nearest(said[0], ("comment",))):
        return Question(Topic.GUIDE, Wanted.LIST, guide=tuple(w for w in words if w not in SILENT and w != "comment"))
    for phrase, topic in PHRASES:
        if said != words and phrase <= set(said) and {w for w in said if w not in SILENT} <= phrase | ABOUT_US:
            return Question(topic, Wanted.LIST)
    r = _read(said, school)
    q = _question(said, r, school)
    return replace(q, words=tuple(words)) if isinstance(q, Unclear) else q


def _question(words: list[str], r: _Reading, school: SchoolWords) -> Question | Unclear:
    if r.no_such_class:
        return Unclear((r.no_such_class,), "CLASS")
    if (r.sections or r.options) and not _in_sections(r, school):
        return Unclear((_place(r),), "CLASS")
    topic = _topic(r)
    named = _is_a_name(r, topic)
    if r.unknown and not named:
        return Unclear(tuple(r.unknown), "WORDS")
    if named:
        topic = Topic.PUPIL_ACCOUNT
    elif topic is Topic.PUPIL_ACCOUNT:
        topic = None                                                     # « la situation »: of whom?
    if Idea.PARENT in r.ideas and topic not in (Topic.UNPAID, Topic.IN_ORDER, Topic.RECEIVED):
        return Unclear(("parents",), "WORDS")       # how many families: their own screen
    if topic is None:
        return Unclear(("caisse",), "WORDS") if Idea.DESK in r.ideas else Unclear()
    question = Question(topic, _wanted(r, topic), classes=_in_sections(r, school), place=_place(r), month=r.month, fee=r.fee, span=r.span,
                        currency=r.currency, months=r.months, corrected=tuple(r.corrected), name=" ".join(r.unknown) if named else "", ages=r.ages, tranche=r.tranche,
                        gender="F" if Idea.GIRL in r.ideas and Idea.BOY not in r.ideas else "M" if Idea.BOY in r.ideas and Idea.GIRL not in r.ideas else None)
    if topic is Topic.STAFF:
        kinds = [code for idea, code in ((Idea.TEACHER, "ENSEIGNANT"), (Idea.OFFICE, "ADMINISTRATIF"), (Idea.WORKER, "OUVRIER")) if idea in r.ideas]
        if len(kinds) > 1:
            return Unclear(("plusieurs catégories d’agents à la fois",), "FILTER")
        question = replace(question, staff=kinds[0] if kinds else None)
    if Idea.MOST in r.ideas:
        question = replace(question, rank="CLASS" if Idea.CLASS in r.ideas else "PUPIL")
    if topic is Topic.DEPARTURES:
        kinds = ((Idea.DROPOUT, "ABANDON"), (Idea.TRANSFER, "TRANSFER"), (Idea.DEATH, "DEATH"))
        question = replace(question, events=tuple(code for idea, code in kinds if idea in r.ideas))
    if topic is Topic.ABSENCES:
        kinds = ((Idea.ABSENT, "ABSENT"), (Idea.LATE, "LATE"), (Idea.PRESENT, "PRESENT"))
        question = replace(question, events=tuple(code for idea, code in kinds if idea in r.ideas))
    refused = _beyond(question, r)
    return Unclear(refused, "FILTER") if refused else question


def _beyond(q: Question, r: _Reading) -> tuple[str, ...]:
    if q.rank and not (q.topic is Topic.UNPAID or (q.topic is Topic.HEADCOUNT and q.rank == "CLASS")):
        return ("« le plus »",)
    if Idea.COMPARE in r.ideas and q.topic not in (Topic.RECEIVED, Topic.SPENT):
        return ("la comparaison, que je fais seulement pour l’argent encaissé et dépensé",)
    asked = {"classes": q.classes, "month": q.month, "fee": q.fee, "currency": q.currency, "gender": q.gender, "ages": q.ages, "tranche": q.tranche}
    limits = [k for k, v in asked.items() if v] + ([q.span.value] if q.span else [])
    can = CAN[q.topic]
    if q.topic is Topic.HEADCOUNT and (q.ages or q.wanted is Wanted.AGE) and (q.month or q.span is Span.LAST_MONTH or q.rank):
        return ("l’âge à une autre date qu’aujourd’hui",)
    if q.month and q.tranche:
        return ("un mois et une tranche à la fois",)
    if q.months and q.topic is not Topic.PUPIL_ACCOUNT:
        return ("le nombre de mois, que je compte seulement pour un élève nommé",)
    if q.topic in (Topic.UNPAID, Topic.IN_ORDER) and (Idea.IN_ORDER in r.ideas or Idea.OWE in r.ideas):
        can |= {"TODAY"}                    # « en ordre aujourd’hui » is clear; « ont payé aujourd’hui » is another question
    return tuple(LIMIT_SAID[k] for k in limits if k not in can)


# ---------------------------------------------------------------------------------------------------- reading the words
def _read(words: list[str], school: SchoolWords) -> _Reading:
    r = _Reading(one_pupil="eleve" in words or "enfant" in words)
    r.money_first = next((w in SUMS for w in words if w in SUMS or IDEA_OF.get(w) in _PEOPLE), False)
    words, i, a_month = _tranche_out(_fees_out(words, school, r), r), 0, False
    words, r.ages = ages_out(words)
    if _is_a_crowd(words):                       # never for one person: a pupil may be called « Général »
        words, r.options = options_out(words, school.classes, _NO_OPTION)
    while i < len(words):
        w, following = words[i], words[i + 1] if i + 1 < len(words) else ""
        if w[:-1].isdigit() and w.endswith("e"):
            i = _class(words, i, school, r)
            continue
        if w in _LAST and following in ("dernier", "derniere", "passe", "passee"):
            # « compare ce mois au mois passé »: the comparison is given with the first period
            if not ("compare" in words or "comparer" in words) or r.span is None:
                if not _once(r, "span", _LAST[w]):
                    r.unknown.append(w)
            i += 2
            continue
        if w in ("le", "la", "les") and following == "plus":
            r.ideas.add(Idea.MOST)
            i += 2
            continue
        if w == "section" and "plus" in words:
            r.unknown.append(w)                  # only classes and pupils are ranked
        if (w, following) in (("par", "classe"), ("par", "classes"), ("depuis", "rentree")):
            i += 1 if following == "rentree" else 2
            continue
        if w == "par" and following in ("option", "options", "filiere", "filieres"):
            r.ideas.add(Idea.OPTION)
            i += 2
            continue
        if w == "depuis" and words[i + 1:i + 3] == ["la", "rentree"]:
            i += 1
            continue
        if (w in COUNTED and before_it(words, i) not in OF) or (w in SILENT and w not in _KNOWN):
            i += 1
            continue
        if w in ("recu", "recus") and before_it(words, i) in OF:
            r.unknown.append("reçu")            # « combien de reçus »: the papers, not the money
            r.stopped = True
            i += 1
            continue
        if w == "mois":
            before = next((x for x in reversed(words[:i]) if x not in ("de", "d")), "")
            named = next((x for x in words[i + 1:] if x not in ("de", "d", "du")), "")
            if before in ("combien", "quel", "quels", "nombre", "les", "des") and not (before in ("les", "des") and named in MONTHS):
                r.months = True
            else:
                a_month = True
        elif w in STOPPING or (w in _KNOWN and not _known(w, r)):
            r.unknown.append(w)
            r.stopped = True
        elif w not in _KNOWN and w not in SILENT:
            bare = without_elision(w)
            meant = nearest(w, _KNOWN) or (bare and (bare if bare in IDEA_OF else nearest(bare, _KNOWN)))
            if meant and _known(meant, r):
                r.corrected.append((w, meant))
            else:
                r.unknown.append(w)
        i += 1
    _settle(r)
    if a_month and r.month is None and r.span is None:
        r.span = Span.MONTH
    return r


SUMS = frozenset({"montant", "somme", "argent"})
_PEOPLE = frozenset({Idea.PUPIL, Idea.GIRL, Idea.BOY})
COUNTED = frozenset("compte comptes comptee comptees compter comptent comptons".split())       # « sont comptés », never « un compte »
OF = frozenset({"de", "des", "un", "une", "le", "les", "leur", "leurs", "mon", "son", "du", "d"})


def before_it(words: list[str], i: int) -> str:
    return words[i - 1] if i else ""


def _settle(r: _Reading) -> None:
    """Words whose sense depends on the others: « effectif du personnel », « articles finis », « frais d’inscription »."""
    has = r.ideas.__contains__
    if has(Idea.OPTION) and r.options:
        r.ideas -= {Idea.OPTION}                                           # « l’option mécanique »: the classes of it
    if r.ages and not has(Idea.PUPIL) and not r.ideas & {Idea.STAFF, Idea.TEACHER, Idea.OFFICE, Idea.WORKER}:
        r.ideas |= {Idea.PUPIL}
    staff = r.ideas & {Idea.STAFF, Idea.TEACHER, Idea.OFFICE, Idea.WORKER}
    if has(Idea.SIZE):
        r.ideas = (r.ideas - {Idea.SIZE}) | ({Idea.COUNT} if staff else {Idea.COUNT, Idea.PUPIL})
    if has(Idea.FINISHED):
        if has(Idea.STOCK):
            r.ideas = (r.ideas - {Idea.FINISHED}) | {Idea.LOW}
        elif has(Idea.PAY) or r.month is not None:
            r.ideas = (r.ideas - {Idea.FINISHED}) | {Idea.PAY}
        else:
            r.unknown.append("fini")
            r.stopped = True
    if has(Idea.STOCK) and has(Idea.ABSENT):                               # « qu’est-ce qui manque dans le stock »
        r.ideas = (r.ideas - {Idea.ABSENT}) | {Idea.LOW}
    money = r.ideas & {Idea.PAY, Idea.OWE, Idea.RECEIVED, Idea.IN_ORDER, Idea.LATE}
    if r.fee and not money and r.currency is None and all(IDEA_OF.get(t) is Idea.ENROLLED for t in tokens(r.fee.label) if t not in SILENT):
        r.fee = None                                                       # « combien d’inscriptions »: the pupils, not the fee
        r.ideas |= {Idea.ENROLLED}
    if has(Idea.ENROLLED) and not money and not staff:
        r.ideas |= {Idea.PUPIL}


def _known(w: str, r: _Reading) -> bool:
    if w in IDEA_OF:
        r.ideas.add(IDEA_OF[w])
    elif w in SECTIONS:
        r.sections.add(SECTIONS[w])
    elif w in MONTHS:
        return _once(r, "month", MONTHS[w])
    elif w in CURRENCIES:
        return _once(r, "currency", CURRENCIES[w])
    elif w in SPANS:
        return _once(r, "span", SPANS[w])
    else:
        return False
    return True


def _once(r: _Reading, what: str, value: object) -> bool:
    """« septembre et octobre »: the second month is not understood, rather than taking the place of the first."""
    if getattr(r, what) not in (None, value):
        return False
    setattr(r, what, value)
    return True


def _fees_out(words: list[str], school: SchoolWords, r: _Reading) -> list[str]:
    """The longest name of a fee of the school written in the question, taken out of it."""
    left = list(words)
    for fee in sorted(school.fees, key=lambda f: -len([t for t in tokens(f.label) if t not in SILENT])):
        name = [t for t in tokens(fee.label) if t not in SILENT]
        if not name or all(IDEA_OF.get(t, Idea.ENROLLED) is not Idea.ENROLLED for t in name):
            continue
        # « était » is not the fee « État »: a word with a sense of its own is never a misspelt fee
        spots = [next((i for i, w in enumerate(left) if w == t or (w not in _NO_OPTION and nearest(w, (t,)))), None) for t in name]
        if None not in spots and len(set(spots)) == len(spots):
            r.fee = fee
            return [w for i, w in enumerate(left) if i not in spots]
    return left


CROWD = frozenset({Idea.PUPIL, Idea.GIRL, Idea.BOY, Idea.CLASS, Idea.OPTION, Idea.RATE, Idea.RECOVERY, Idea.SIZE})
ONE = frozenset({"eleve", "enfant", "fille", "garcon"})


def _is_a_crowd(words: list[str]) -> bool:
    return any(w == "en" or (w[:-1].isdigit() and w.endswith("e")) or (IDEA_OF.get(w) in CROWD and w not in ONE) for w in words)


def _tranche_out(words: list[str], r: _Reading) -> list[str]:
    """« la première tranche », « tranche 2 »: which part of a fee."""
    for i, w in enumerate(words):
        if w in PARTS:
            for j in (i - 1, i + 1):
                if 0 <= j < len(words) and words[j] in TRANCHES:
                    r.tranche = TRANCHES[words[j]]
                    return [x for n, x in enumerate(words) if n not in (i, j)]
    return words


HAS = frozenset("combien le la les un une des deja encore t eu plus quel quelle paye recu verse solde regle beaucoup".split())


def _class(words: list[str], i: int, school: SchoolWords, r: _Reading) -> int:
    """« 7e » = every 7e; « 7e A » = that one. The words that follow count only when a class of the school bears them."""
    said, found = [words[i]], [c for c in school.classes if words[i] in tokens(c.label)]
    j = i + 1
    while found and j < len(words):
        section = SECTIONS.get(words[j])
        if words[j] == "a" and j + 1 < len(words) and words[j + 1] in HAS:
            break                                # « la 7e a combien d’élèves »: the verb, not the class A
        narrower = [c for c in found if words[j] in tokens(c.label)[1:] or (section and c.section_code.upper() == section)]
        if not narrower:
            break
        found, said, j = narrower, [*said, words[j]], j + 1
    if not found:
        r.no_such_class = words[i]
        return j
    r.classes = tuple(dict.fromkeys((*r.classes, *found)))
    r.place = f"{r.place} et {_said(said)}" if r.place else _said(said)
    return j


def _said(words: list[str]) -> str:
    return " ".join(w if w in SECTIONS else ("1re" if w == "1e" else w.upper() if len(w) <= 3 and not w[0].isdigit() else w) for w in words)


# ------------------------------------------------------------------------------------------------- what it is about
def _topic(r: _Reading) -> Topic | None:
    """None when the words fit no question the engine answers, or fit two: it then says so."""
    has = r.ideas.__contains__
    no = has(Idea.NOT)
    asked = r.ideas - {Idea.COUNT, Idea.WHO}
    people = bool(asked & _PEOPLE)
    if has(Idea.BRIEF):
        return Topic.BRIEFING if asked == {Idea.BRIEF} else None
    if has(Idea.STOCK) or has(Idea.LOW):
        return Topic.STOCK if asked == {Idea.STOCK, Idea.LOW} else None
    staff = {Idea.STAFF, Idea.TEACHER, Idea.OFFICE, Idea.WORKER}
    if asked & staff:
        return Topic.STAFF if asked <= staff and has(Idea.COUNT) else None       # a list of people: their own screen
    money = has(Idea.PAY) or has(Idea.OWE) or r.fee is not None or r.currency is not None or r.tranche is not None
    if has(Idea.OPTION):
        return Topic.OPTIONS if asked <= {Idea.OPTION, Idea.PUPIL, Idea.CLASS} else None
    if has(Idea.AGE):
        return Topic.HEADCOUNT if asked <= {Idea.AGE, Idea.CLASS, Idea.ENROLLED, *_PEOPLE} and not no and not money else None
    if has(Idea.RECOVERY) or (has(Idea.RATE) and (money or has(Idea.IN_ORDER) or has(Idea.RECEIVED)) and not has(Idea.ABSENT) and not has(Idea.PRESENT)):
        return Topic.RECOVERY if not r.ideas & {Idea.GIRL, Idea.BOY} and not r.ages else None
    if has(Idea.RATE) and not asked - {Idea.RATE, Idea.CLASS, Idea.PUPIL} and not r.ages and not r.classes and not r.sections:
        return Topic.RECOVERY if r.month or r.span else None             # « le taux de septembre »: of what is paid, in a school
    if has(Idea.DESK) and not has(Idea.RECEIVED) and not has(Idea.SPENT):
        return None                                                      # what is in the desk now: only the desk itself says it
    if has(Idea.ABSENT) or has(Idea.PRESENT) or (has(Idea.LATE) and not money and r.month is None):
        return None if no else Topic.ABSENCES
    if has(Idea.SPENT):
        return None if no else Topic.SPENT
    if has(Idea.LATE):
        return None if no else Topic.UNPAID
    if has(Idea.OWE):
        return Topic.UNPAID if not no else None if has(Idea.PAY) else Topic.IN_ORDER     # « n’ont pas de dette »
    if has(Idea.RECEIVED):
        return None if no or (people and not has(Idea.PAY) and not r.money_first) else Topic.RECEIVED     # « élèves entrés » is not money
    if has(Idea.PAY) or has(Idea.IN_ORDER):
        return Topic.UNPAID if no else Topic.IN_ORDER
    if no:
        return None
    if has(Idea.ACCOUNT):
        return Topic.PUPIL_ACCOUNT
    if has(Idea.DROPOUT) or has(Idea.TRANSFER) or has(Idea.DEATH):
        return Topic.DEPARTURES
    if people and has(Idea.ENROLLED) and (r.month or r.span not in (None, Span.YEAR)):
        return Topic.ENROLLED if r.fee is None and r.currency is None else None
    if people:
        return Topic.HEADCOUNT if r.fee is None and r.currency is None else None
    return Topic.CLASSES if has(Idea.CLASS) else None


def _is_a_name(r: _Reading, topic: Topic | None) -> bool:
    """« Combien doit Kabongo Amani ? »: one person, never a group."""
    group = {Idea.GIRL, Idea.BOY, Idea.CLASS, Idea.PARENT} & r.ideas or (Idea.PUPIL in r.ideas and not r.one_pupil)
    return bool(r.unknown) and not r.stopped and not group and not r.classes and not r.sections and topic in (Topic.UNPAID, Topic.IN_ORDER, Topic.PUPIL_ACCOUNT) \
        and all(w.isalpha() and len(w) > 2 for w in r.unknown) and len(r.unknown) <= 4


def _wanted(r: _Reading, topic: Topic) -> Wanted:
    has = r.ideas.__contains__
    if topic is Topic.PUPIL_ACCOUNT:
        return Wanted.AMOUNT if has(Idea.OWE) and not r.months else Wanted.LIST       # « combien doit-il ? »: the amount first
    if topic in (Topic.RECEIVED, Topic.SPENT):
        return Wanted.AMOUNT
    if has(Idea.AGE) and topic is Topic.HEADCOUNT:
        return Wanted.AGE
    if topic is Topic.RECOVERY or has(Idea.RATE):
        return Wanted.RATE
    if topic is Topic.ENROLLED:
        return Wanted.NUMBER                                    # « les inscriptions de septembre »: how many, class by class
    people = has(Idea.PUPIL) or has(Idea.GIRL) or has(Idea.BOY)
    if topic is Topic.UNPAID and has(Idea.COUNT) and (r.money_first or (has(Idea.OWE) and not people)):
        return Wanted.AMOUNT                                    # « Combien reste-t-il à payer ? »
    return Wanted.NUMBER if has(Idea.COUNT) else Wanted.LIST


def _in_sections(r: _Reading, school: SchoolWords) -> tuple[SchoolClass, ...]:
    if not r.sections and not r.options:
        return r.classes
    return tuple(c for c in (r.classes or school.classes) if (not r.sections or c.section_code.upper() in r.sections) and (not r.options or c.option in r.options))


def _place(r: _Reading) -> str:
    names = [label for label, code in SECTIONS.items() if code in r.sections]
    return " ".join(x for x in (r.place, " et ".join(names), named_together(r.options)) if x)
