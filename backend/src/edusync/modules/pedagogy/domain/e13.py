"""E13 — the « points scolaires » of the 4e des humanités (V2, owner 2026-11-27).

The school decides (the titular with the préfet) the percentage of the year of every pupil of a 4e class; that percentage
is what goes to the national level (fiche E13). The archive bulletins must then show marks that give exactly that
percentage — the titulars used to redo every bulletin by hand. Here, in a few milliseconds:

* the target total is the general maximum × the percentage (half up), so that the bulletin's percentage (one decimal)
  rounds back to the E13 integer;
* the pupil's PROFILE is kept (owner: « fort là où il est fort, faible là où il est faible »): every mark is his real mark
  scaled by one factor, then rounded, within each maximum, the rounding difference given to the marks closest to it;
* nothing is forced: a weak course may stay under the half (the deliberation's rules still apply afterwards);
* a missing mark takes the pupil's own average ratio (or the target when he has none), so the bulletin is complete.
"""
from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal

from edusync.modules.pedagogy.domain import results as rs


class E13Error(ValueError):
    pass


def target_total(percent: int, maximum: int) -> int:
    """The total that gives exactly this percentage once the bulletin's one-decimal percentage is rounded."""
    if not 0 <= percent <= 100:
        raise E13Error("Le pourcentage E13 est un nombre entier de 0 à 100")
    total = int((Decimal(percent) * maximum / 100).quantize(Decimal(1), rounding=ROUND_HALF_UP))
    for candidate in (total, total - 1, total + 1, total - 2, total + 2):
        if 0 <= candidate <= maximum and _rounded(candidate, maximum) == percent:
            return candidate
    raise E13Error("Le maximum général de cette classe est trop petit pour ce pourcentage")


def _rounded(total: int, maximum: int) -> int:
    shown = rs.percent(total, maximum)                     # one decimal, as on the bulletin
    return int(shown.quantize(Decimal(1), rounding=ROUND_HALF_UP)) if shown is not None else 0


def cells(lines: list[rs.Line], structure: str) -> list[tuple[rs.Line, str, int]]:
    """Every mark of the year that counts: (course, simple period, maximum)."""
    year = dict(rs.STRUCTURES[structure])["TG"]
    return [(line, p, line.maxima[p]) for line in lines if line.calculable for p in year if line.applies(p)]


def rescale(lines: list[rs.Line], structure: str, marks: dict[str, dict[str, int]], percent: int) -> dict[str, dict[str, int]]:
    """The pupil's new marks (course → period → value) whose year total gives `percent`, his profile kept."""
    slots = cells(lines, structure)
    maximum = sum(m for _, _, m in slots)
    if maximum <= 0:
        raise E13Error("Aucun cours compté pour l'année dans cette classe")
    goal = target_total(percent, maximum)
    known = [(marks.get(line.course_code, {}).get(p), m) for line, p, m in slots]
    got = sum(v for v, _ in known if v is not None)
    of = sum(m for v, m in known if v is not None)
    fallback = (got / of) if of else percent / 100
    ratios = [(v / m) if v is not None else fallback for v, m in known]
    if not any(ratios):
        ratios = [1.0] * len(ratios)                       # nothing at all: an even profile

    def total_for(scale: float) -> float:
        return sum(min(m, max(0.0, r * scale * m)) for r, (_, m) in zip(ratios, known))
    low, high = 0.0, 1.0
    while total_for(high) < goal and high < 1e6:
        high *= 2
    for _ in range(80):                                    # the factor that gives the goal (marks capped at their maximum)
        mid = (low + high) / 2
        low, high = (mid, high) if total_for(mid) < goal else (low, mid)
    exact = [min(m, max(0.0, r * high * m)) for r, (_, m) in zip(ratios, known)]
    values = [int(x) for x in exact]
    # the rounding difference goes, one point at a time, to the marks whose exact value is closest to the next point
    diff = goal - sum(values)
    order = sorted(range(len(values)), key=lambda i: exact[i] - values[i], reverse=diff > 0)
    k = 0
    while diff and k < 10 * len(values) + 10:
        i = order[k % len(order)]
        step = 1 if diff > 0 else -1
        if 0 <= values[i] + step <= known[i][1]:
            values[i] += step
            diff -= step
        k += 1
    if diff:
        raise E13Error("Impossible d'atteindre ce pourcentage avec les maxima de la classe")
    out: dict[str, dict[str, int]] = {}
    for (line, p, _), v in zip(slots, values):
        out.setdefault(line.course_code, {})[p] = v
    return out
