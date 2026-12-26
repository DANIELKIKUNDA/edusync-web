"""A pupil changes class during the year (V2 lot 4f, owner 2026-11-26: « les cotes des cours qui se trouvent dans l'autre
classe les suivent directement »). Pure.

Every mark of a course that the new class also teaches moves with him; when the new programme has another maximum for
that period, the mark is converted like a change of the State's model: round(mark ÷ old max × new max), half up. A mark
of a course the new class does not teach stays with the old class (history). Never overwrites a mark already in the new class."""
from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any

from edusync.modules.pedagogy.domain.model_change import convert


@dataclass(frozen=True, slots=True)
class MovedMark:
    mark: Mapping[str, Any]
    value: int | None
    maximum: int


def marks_that_follow(marks: Iterable[Mapping[str, Any]], maxima: Mapping[str, Mapping[str, int]], taken: set[tuple[str, str]]) -> list[MovedMark]:
    out = []
    for m in marks:
        new_max = maxima.get(m["course_code"], {}).get(m["period_code"], 0)
        if new_max <= 0 or (m["course_code"], m["period_code"]) in taken:
            continue
        value, old_max = m["value"], int(m["max_value"]) if m["max_value"] is not None else 0
        if m["status"] == "NOTE" and value is not None and old_max != new_max:
            value = convert(int(value), old_max, new_max)
        out.append(MovedMark(m, value, new_max))
    return out
