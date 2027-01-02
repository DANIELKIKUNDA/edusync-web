"""Which pupils a question is about, said by their age: « qui ont 13 ans », « de moins de 10 ans », « entre 10 et 12 ans ».

Ages are in full years on the day of the question: « plus de 15 ans » is 16 and over, and the answer says it that way."""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date

OLDEST = 99
_Y = r"(?: ans?)"
AGE_WORDS = frozenset({"age", "ages", "agee", "agees"})
NUMBERS = {w: n for n, w in enumerate("deux trois quatre cinq six sept huit neuf dix onze douze treize quatorze quinze seize".split(), 2)}
# (what is said, group of the youngest, what is added to it, group of the oldest, what is added to it); group 0: no limit. The first that fits is read.
AGES: tuple[tuple[str, int, int, int, int], ...] = (
    (rf"\bentre (\d{{1,2}}){_Y}? et (\d{{1,2}}){_Y}?(?= |$)", 1, 0, 2, 0),
    (rf"\b(?:de )?(\d{{1,2}}){_Y}? a (\d{{1,2}}){_Y}?(?= |$)", 1, 0, 2, 0),
    (rf"\b(?:au moins|a partir de|minimum) (\d{{1,2}}){_Y}?(?= |$)", 1, 0, 0, 0),
    (rf"\b(?:au plus|jusqu a|maximum) (\d{{1,2}}){_Y}?(?= |$)", 0, 0, 1, 0),
    (rf"\b(\d{{1,2}}){_Y}? (?:et|ou) (?:plus|au dessus)(?= |$)", 1, 0, 0, 0),
    (rf"\b(\d{{1,2}}){_Y}? (?:et|ou) (?:moins|au dessous|en dessous)(?= |$)", 0, 0, 1, 0),
    (rf"\b(?:plus (?:vieux |ages? |agees? )?(?:de|que)|(?:est |sont )?superieure?s? a|au dessus de|depassent|depasse|ont depasse|a depasse) (\d{{1,2}}){_Y}?(?= |$)", 1, 1, 0, 0),
    (rf"\b(?:moins (?:ages? |agees? )?(?:de|que)|(?:est |sont )?inferieure?s? a|en dessous de|au dessous de) (\d{{1,2}}){_Y}?(?= |$)", 0, 0, 1, -1),
    (rf"\b(\d{{1,2}}){_Y}? (?:et|ou) (\d{{1,2}}){_Y}?(?= |$)", 1, 0, 2, 0),
    (rf"\b(\d{{1,2}}){_Y}?(?= |$)", 1, 0, 1, 0))
_READ = tuple((re.compile(p), *more) for p, *more in AGES)
_SPELT = re.compile(rf"\b({'|'.join(NUMBERS)})(?= ans?\b)")
_YEARS = re.compile(r"\bans?\b")


@dataclass(frozen=True, slots=True)
class Ages:
    youngest: int
    oldest: int

    def has(self, age: int | None) -> bool:
        return age is not None and self.youngest <= age <= self.oldest


def ages_out(words: list[str]) -> tuple[list[str], Ages | None]:
    """The ages of the question, and its words without them. Numbers are ages only beside « ans », or in a question about the age."""
    text = _SPELT.sub(lambda m: str(NUMBERS[m.group(1)]), " ".join(words))
    about_age = bool(AGE_WORDS & set(words))
    for pattern, young, more, old, less in _READ:
        m = pattern.search(text)
        if m is None or not (about_age or _YEARS.search(m.group(0))):
            continue
        first, last = int(m.group(young)) + more if young else 0, int(m.group(old)) + less if old else OLDEST
        if first > last or (" ou " in m.group(0) and young and old and last != first + 1):
            return words, None                       # « 10 ou 15 ans » is not « de 10 à 15 ans »
        left = f"{text[:m.start()]} {text[m.end():]}".split()
        return [w for w in left if w not in AGE_WORDS], Ages(first, last)
    return words, None


def age_on(day: date, born: date) -> int:
    return day.year - born.year - ((day.month, day.day) < (born.month, born.day))


def said(ages: Ages) -> str:
    """« 13 ans », « de 10 à 12 ans », « 16 ans et plus », « 9 ans et moins »."""
    if ages.youngest == ages.oldest:
        return f"{ages.youngest} an{'s' if ages.youngest > 1 else ''}"
    if ages.oldest == OLDEST:
        return f"{ages.youngest} ans et plus"
    return f"{ages.oldest} ans et moins" if not ages.youngest else f"de {ages.youngest} à {ages.oldest} ans"
