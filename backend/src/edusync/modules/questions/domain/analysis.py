"""What an analyst adds to a figure: compared with what, where it comes from, where to begin. Facts only, from the figures of the
screens: the engine never explains why, because it does not know it."""
from __future__ import annotations

from collections.abc import Iterable, Mapping
from decimal import Decimal
from typing import Any

HALF = Decimal(50)                               # a few that make half of the whole are worth naming


def percent(part: Decimal, whole: Decimal) -> int:
    return int((part * 100 / whole).to_integral_value()) if whole > 0 else 0


def tenths(part: Any, whole: Any) -> str:
    """One decimal, in French, as the screens round it; « 57 », « 57,4 »."""
    p, w = Decimal(str(part)), Decimal(str(whole))
    return f"{(p / w).quantize(Decimal('0.1')):f}".replace(".", ",").removesuffix(",0") if w > 0 else "0"


def rate(part: Any, whole: Any) -> str:
    """« 57 % », « 57,4 % »."""
    return f"{tenths(Decimal(str(part)) * 100, whole)} %"


def change(now: Decimal, then: Decimal) -> tuple[str, int] | None:
    """(MORE | LESS | SAME, how many percent). None when there was nothing before: no percentage of nothing."""
    if then <= 0:
        return None
    gap = percent(abs(now - then), then)
    return ("SAME", 0) if gap == 0 else ("MORE" if now > then else "LESS", gap)


def shares(lines: Iterable[tuple[str, Decimal]]) -> list[tuple[str, Decimal, int]]:
    """The parts of a whole, the greatest first. Nothing when a part is negative (more cancelled than received): a share would lie."""
    kept = [(name, v) for name, v in lines if v]
    if any(v < 0 for _, v in kept):
        return []
    whole = sum((v for _, v in kept), Decimal(0))
    return [(name, v, percent(v, whole)) for name, v in sorted(kept, key=lambda x: (-x[1], x[0]))]


def where_to_begin(classes: Iterable[Mapping[str, Any]]) -> tuple[list[str], int] | None:
    """The fewest classes, three at most, that owe half of what is left. None when the debt is spread out, or among few classes."""
    owing = shares((c["label"], c["remaining"]) for c in classes)
    if len(owing) < 4:
        return None
    whole, sum_, names = sum(v for _, v, _ in owing), Decimal(0), []
    for name, v, _ in owing[:3]:
        sum_ += v
        names.append(name)
        if sum_ * 100 >= HALF * whole:
            return names, percent(sum_, whole)
    return None
