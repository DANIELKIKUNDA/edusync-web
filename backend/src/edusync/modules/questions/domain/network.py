"""A question about several schools at once: those of an organisation, or of the whole platform (owner, 02/01/2027: « combien d'écoles
de Lubumbashi organisent la mécanique auto ? », « combien d'élèves de ma province ont moins de 10 ans ? »).

The words are read by the very engine of the schools: a level, a section, an option are « which classes », here of every school. What is
added is only what one school does not have: places, schools by their names, and « quelle école… le plus »."""
from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass, replace

from edusync.modules.questions.domain.question import Question, SchoolClass, SchoolWords, Topic, Unclear, Wanted
from edusync.modules.questions.domain.understanding import _in_sections, _place, _read, understand
from edusync.modules.questions.domain.vocabulary import IDEA_OF, SILENT, STOPPING, Idea
from edusync.modules.questions.domain.words import nearest, tokens

SCHOOL_WORDS = frozenset("ecole ecoles etablissement etablissements institution institutions".split())
MANY = frozenset("ecoles etablissements institutions".split())
# « ma province éducationnelle », « mon organisation »: everything one may see
ALL_OF_IT = frozenset("province provinces educationnelle educationnel sous division reseau organisation coordination ville territoire commune plateforme national nationale pays republique congo rdc".split())
GENERIC = frozenset("ecole complexe scolaire college lycee institut groupe etablissement centre les la le l de du des d et".split())

KINDS = frozenset("complexe scolaire college lycee institut groupe centre".split())
_GREAT, _SMALL = frozenset("grand grande haut haute eleve elevee bon bonne fort forte".split()), frozenset("petit petite bas basse faible mauvais mauvaise".split())


@dataclass(frozen=True, slots=True)
class School:
    """A school the person follows. `groups`: what its classes are, each a section, a level and an option."""
    id: str
    name: str
    places: tuple[str, ...] = ()                     # city, commune, province, educational province
    active: bool = True
    groups: tuple[SchoolClass, ...] = ()


@dataclass(frozen=True, slots=True)
class NetworkQuestion:
    about: str                                       # SCHOOLS | PUPILS
    question: Question
    schools: tuple[School, ...]                      # those the question is limited to
    where: str = ""                                  # « à Lubumbashi », the name of a school
    rank: str | None = None                          # MOST | LEAST
    narrowed: bool = False


def every_group(schools: Iterable[School]) -> tuple[SchoolClass, ...]:
    return tuple({g.id: g for s in schools for g in s.groups}.values())


def _spots(words: list[str], name: Sequence[str]) -> list[int] | None:
    """Where every word of a name stands in the question."""
    found = [next((i for i, w in enumerate(words) if w == n or (len(n) >= 5 and w not in IDEA_OF and w not in SILENT and nearest(w, (n,)))), None) for n in name]
    return [i for i in found if i is not None] if found and None not in found and len(set(found)) == len(found) else None


def _places_out(words: list[str], schools: Sequence[School]) -> tuple[list[str], tuple[School, ...], list[str]]:
    """« de Lubumbashi », « à Likasi ou Kolwezi »: the schools there, in any of the places."""
    kept, said, left = [], [], list(words)
    for place in sorted({p for s in schools for p in s.places if p}, key=lambda p: (-len(tokens(p)), p)):
        name = [t for t in tokens(place) if t not in GENERIC]
        spots = _spots(left, name) if name else None
        if spots:
            left = [w for i, w in enumerate(left) if i not in spots]
            said.append(place)
            kept += [s for s in schools if place in s.places and s not in kept]
    return left, tuple(kept), said


def _names_out(words: list[str], schools: Sequence[School]) -> tuple[list[str], tuple[School, ...]]:
    """A school by its name; the kind of school (« Complexe scolaire ») need not be written."""
    for s in sorted(schools, key=lambda s: -len(tokens(s.name))):
        spots = _spots(words, [t for t in tokens(s.name) if t not in GENERIC])
        if spots:
            return [w for i, w in enumerate(words) if i not in spots and w not in KINDS], (s,)
    return words, ()


def _rank(words: list[str]) -> tuple[list[str], str | None]:
    """« le plus de filles », « le meilleur taux », « le plus faible taux »."""
    for i in range(len(words) - 1):
        if words[i] not in ("le", "la", "les"):
            continue
        said, after = words[i + 1], words[i + 2] if i + 2 < len(words) else ""
        if said in ("meilleur", "meilleure"):
            return words[:i] + words[i + 2:], "MOST"
        if said in ("plus", "moins"):
            more = (said == "plus") is not (after in _SMALL)
            return words[:i] + words[i + (3 if after in _GREAT | _SMALL else 2):], "MOST" if more else "LEAST"
    return words, None


def understand_network(text: str, schools: Sequence[School], taught: SchoolWords = SchoolWords()) -> NetworkQuestion | Unclear:
    words = tokens(text)
    words, named = _names_out(words, schools)
    words, there, said = _places_out(words, schools)
    seen = tuple(named or there or schools)
    where = named[0].name if named else " et ".join(said)
    about_schools = bool(SCHOOL_WORDS & set(words))
    rank = None
    if about_schools:
        words, rank = _rank(words)
    by_school = "par" in words and about_schools
    rest = [w for w in words if w not in SCHOOL_WORDS and w not in ALL_OF_IT and not (w == "par" and by_school)]
    known = SchoolWords(every_group(seen), (), taught.taught)
    inner = understand(" ".join(rest), known)
    only_schools = bool(MANY & set(words)) and rank is None and (isinstance(inner, Unclear) or inner.topic in (Topic.CLASSES, Topic.OPTIONS)) \
        and not {IDEA_OF.get(w) for w in rest} & {Idea.PUPIL, Idea.GIRL, Idea.BOY, Idea.PAY, Idea.DROPOUT, Idea.CLASS}
    if only_schools:
        r = _read([*rest, "option"], known)              # « organisent la mécanique »: « option » is understood
        groups = _in_sections(r, known)
        if r.no_such_class:
            return Unclear((r.no_such_class,), "CLASS")
        if r.unknown or any(w in STOPPING for w in rest):
            return Unclear(tuple(r.unknown) or tuple(w for w in rest if w in STOPPING), "WORDS")
        if r.ideas - {Idea.COUNT, Idea.WHO, Idea.OPTION} or r.month or r.fee or r.currency or r.ages:
            return Unclear()
        q = Question(Topic.CLASSES, Wanted.NUMBER if Idea.COUNT in r.ideas else Wanted.LIST, classes=groups, place=_place(r))
        return NetworkQuestion("SCHOOLS", q, seen, where, narrowed=bool(groups or q.place))      # asked and found nowhere: no school, never all of them
    if isinstance(inner, Unclear):
        return inner
    if inner.name or inner.topic is Topic.PUPIL_ACCOUNT:
        return Unclear((inner.name,), "WORDS")           # no pupil by name here: the screens of the school
    if inner.corrected and len(inner.corrected) > 2:
        return Unclear(tuple(t for t, _ in inner.corrected), "WORDS")
    return NetworkQuestion("PUPILS", replace(inner, rank=None), seen, where, rank, bool(inner.classes))
