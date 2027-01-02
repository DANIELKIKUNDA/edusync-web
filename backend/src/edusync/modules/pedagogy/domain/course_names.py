"""Two courses of one class may share a name (« Expression Orale » in Congolese languages and in French): the sub-domain of the
bulletin is added in brackets so that nobody confuses them. Pure."""
from __future__ import annotations

from collections import Counter
from collections.abc import Hashable, Iterable, Mapping


def told_apart(courses: Iterable[tuple[Hashable, str, str, str | None]]) -> Mapping[tuple[Hashable, str], str]:
    """courses: (class, course code, label, sub-domain) of every course of each class. → the name to show, by class and course."""
    known = {(where, code): (label, sub) for where, code, label, sub in courses}
    same = Counter((where, label) for (where, _), (label, _sub) in known.items())
    return {(where, code): f"{label} ({sub.capitalize()})" if same[where, label] > 1 and sub else label for (where, code), (label, sub) in known.items()}
