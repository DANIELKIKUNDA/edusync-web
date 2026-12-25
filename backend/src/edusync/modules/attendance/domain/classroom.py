"""A class as the roll call sees it, and who stands in for its titular. Pure."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date


@dataclass(frozen=True, slots=True)
class Cover:
    id: str
    name: str | None
    mine: bool                      # the person asking is the replacement
    starts_on: date
    ends_on: date


@dataclass(frozen=True, slots=True)
class ClassRoom:
    id: str
    label: str
    section_code: str
    section_label: str
    titular_name: str | None
    mine: bool                      # the person asking is its titular
    pupils: int
    cover: Cover | None = None      # who replaces the titular that day
