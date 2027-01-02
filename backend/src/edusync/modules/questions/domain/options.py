"""The options of the school in a question: « en mécanique auto », « 3e commerciale ». They say WHICH CLASSES, like « 7e » or « primaire »."""
from __future__ import annotations

from collections.abc import Collection, Sequence

from edusync.modules.questions.domain.question import SchoolClass
from edusync.modules.questions.domain.words import nearest, plain, tokens

SHORTEST = 3                                     # « bio » is read « biologie »


def _bears(names: Collection[str], word: str, known: Collection[str]) -> bool:
    return word in names or any(len(word) >= SHORTEST and n.startswith(word) for n in names) or (nearest(word, known) is None and nearest(word, names) is not None)


def options_out(words: list[str], classes: Sequence[SchoolClass], known: Collection[str]) -> tuple[list[str], tuple[str, ...]]:
    """The options named (several when « mécanique » names two of them), and the words without them. `known`: words with another sense."""
    names = {c.option: {*tokens(c.option), *tokens(c.option_code)} for c in classes if c.option}
    found, spots = tuple(names), []
    for i, w in enumerate(words):
        if w in known or any(x.isdigit() for x in w):
            continue
        narrower = tuple(o for o in found if _bears(names[o], w, known))
        if narrower:
            found = narrower
            spots.append(i)
    return ([w for i, w in enumerate(words) if i not in spots], tuple(sorted(found))) if spots else (words, ())


def named_together(options: Sequence[str]) -> str:
    """« Mécanique » for « Mécanique générale » and « Mécanique automobile »: what they have in common."""
    if len(options) < 2:
        return "".join(options)
    shared = [w for w in options[0].split() if all(plain(w) in plain(o).split() for o in options)]
    return " ".join(shared) or " et ".join(options)
