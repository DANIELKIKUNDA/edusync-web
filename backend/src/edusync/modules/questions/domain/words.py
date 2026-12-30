"""Reading a question as it is typed: accents, apostrophes, « 7ème », and the usual spelling mistakes."""
from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable

_ORDINAL = re.compile(r"^(\d{1,2})(?:e|er|ere|re|eme|iem|ieme|em|nd|nde)$")
_ELISION = re.compile(r"\b(?:qu|[cdjlmnst])['’`]", re.IGNORECASE)
# sounds written in several ways, longest first
_SOUNDS = (("eaux", "o"), ("eau", "o"), ("aux", "o"), ("au", "o"), ("ph", "f"), ("qu", "k"), ("ck", "k"), ("ch", "9"), ("gn", "8"),
           ("aient", "e"), ("ait", "e"), ("ais", "e"), ("ai", "e"), ("ei", "e"), ("ez", "e"), ("er", "e"),
           ("om", "on"), ("am", "an"), ("em", "an"), ("en", "an"), ("ym", "in"), ("im", "in"), ("y", "i"), ("h", ""), ("q", "k"), ("w", "v"))


def plain(text: str) -> str:
    folded = unicodedata.normalize("NFKD", text.replace("œ", "oe").replace("Œ", "oe"))
    return "".join(c for c in folded if not unicodedata.combining(c)).lower()


def tokens(text: str) -> list[str]:
    """« Qu'est-ce que la 7ème A doit ? » → est ce que la 7e a doit"""
    found = re.findall(r"[a-z0-9]+", plain(_ELISION.sub(" ", text)))
    return [f"{m.group(1)}e" if (m := _ORDINAL.match(t)) else t for t in found]


def sound(word: str) -> str:
    """The same key for words that are said alike: « konbien » and « combien », « elev » and « élèves »."""
    w = plain(word)
    for written, said in _SOUNDS:
        w = w.replace(written, said)
    w = re.sub(r"c(?=[ei])", "s", w).replace("c", "k").replace("z", "s")
    w = re.sub(r"(.)\1+", r"\1", w)
    return re.sub(r"(?<=..)[estdx]+$", "", w)


def distance(a: str, b: str, limit: int) -> int:
    """Letters to change, add, remove or swap to go from one word to the other; `limit + 1` as soon as it is more."""
    if abs(len(a) - len(b)) > limit:
        return limit + 1
    before: list[int] = []
    line = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        now = [i]
        for j, y in enumerate(b, 1):
            best = min(line[j] + 1, now[j - 1] + 1, line[j - 1] + (x != y))
            if i > 1 and j > 1 and x == b[j - 2] and a[i - 2] == y:
                best = min(best, before[j - 2] + 1)
            now.append(best)
        if min(now) > limit:
            return limit + 1
        before, line = line, now
    return line[-1]


def nearest(word: str, known: Iterable[str]) -> str | None:
    """The known word meant by a misspelt one: said alike, or one letter away. None when nothing is that close, or when two
    words are: « transport » is never read « transfert »."""
    if len(word) < 4 or any(c.isdigit() for c in word):
        return None
    words = [k for k in known if len(k) >= 4]
    said = sound(word)
    alike = [k for k in words if sound(k) == said] if len(said) >= 3 else []
    if not alike and len(word) >= 5:
        alike = [k for k in words if distance(word, k, 1) <= 1]
    if not alike and len(said) >= 6:
        alike = [k for k in words if distance(said, sound(k), 1) <= 1]
    scored = sorted((distance(word, k, 9), k) for k in alike)
    if not scored or (len(scored) > 1 and scored[0][0] == scored[1][0]):
        return None
    return scored[0][1]


def without_elision(word: str) -> str | None:
    """« delev », « nont »: the apostrophe was not typed."""
    return word[1:] if len(word) >= 5 and word[0] in "dlnsjcmt" else None
