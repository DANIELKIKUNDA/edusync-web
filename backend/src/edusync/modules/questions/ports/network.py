"""What the engine reads of several schools. Each figure is the one of the school's own screen; no pupil is ever named here."""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from typing import Protocol

from edusync.modules.questions.domain.network import School
from edusync.modules.questions.domain.phrasing import Saying


@dataclass(frozen=True, slots=True)
class Count:
    """Pupils of one class counted together: no one is named."""
    group: str                                       # id of a SchoolClass of `School.groups`
    rooms: int = 0
    girls: int = 0
    boys: int = 0
    total: int = 0
    enrolled: int = 0
    abandoned: int = 0
    transferred: int = 0


@dataclass(frozen=True, slots=True)
class AgeCount:
    group: str
    gender: str | None
    age: int | None
    pupils: int


@dataclass(frozen=True, slots=True)
class Dues:
    """The money of one school, fees already due."""
    currency: str
    expected: str
    settled: str
    received: Mapping[str, str]                      # today | week | month | year


class NetworkReads(Protocol):
    name: str

    def today(self) -> date: ...
    def sayings(self) -> tuple[Saying, ...]: ...
    def schools(self) -> Sequence[School]: ...
    def missing(self) -> Sequence[tuple[str, str]]:
        """(school, why its figures cannot be read)."""
    def sees(self, subject: str) -> bool:
        """MOVEMENTS | MONEY: what the policy opens."""
    def counts(self, school_id: str) -> Sequence[Count]: ...
    def ages(self, schools: Sequence[str]) -> Mapping[str, Sequence[AgeCount]]: ...
    def dues(self, schools: Sequence[str]) -> Mapping[str, Sequence[Dues]]:
        """A school that does not open its money is not in the answer."""
