"""Reading side: what the screens ask. Nothing here changes anything."""
from __future__ import annotations

from collections.abc import Callable, Mapping
from contextlib import AbstractContextManager
from datetime import date
from typing import Any, Protocol, TypeVar
from uuid import UUID

from edusync.modules.organisations.domain.attendance import Month, SchoolCalls
from edusync.modules.organisations.domain.evolution import LevelCount, SchoolYear
from edusync.modules.organisations.domain.figures import SchoolFigures
from edusync.modules.organisations.domain.money import SchoolMoney
from edusync.modules.organisations.domain.policy import Policy
from edusync.modules.organisations.domain.pupils import Guardian, Pupil
from edusync.modules.organisations.domain.work import SchoolWork
from edusync.modules.parents.ports.child_file import ChildFile
from edusync.modules.pedagogy.ports.honours import HonoursReader

Row = Mapping[str, Any]
T = TypeVar("T")


class OrganisationDirectory(Protocol):
    """The platform's register."""
    def search(self, q: str | None, kind: str | None, status: str | None) -> list[Row]: ...
    def sheet(self, organisation_id: UUID) -> Row | None: ...
    def policy(self, organisation_id: UUID) -> Policy: ...
    def schools(self, organisation_id: UUID) -> list[Row]: ...
    def members(self, organisation_id: UUID) -> list[Row]: ...
    def history(self, organisation_id: UUID) -> list[Row]: ...
    def free_schools(self, q: str | None, limit: int) -> list[Row]: ...


class Access(Protocol):
    """Which organisations this person may open now."""
    def of_person(self, user_id: UUID) -> list[Row]: ...
    def member(self, organisation_id: UUID, user_id: UUID) -> Row | None:
        """name, code, role, when the person, the membership and the organisation are all active."""

    def policy(self, organisation_id: UUID) -> Policy: ...


class Portfolio(Protocol):
    """The schools of ONE organisation, with their modules."""
    def schools(self, organisation_id: UUID, q: str | None = None) -> list[Row]: ...
    def school(self, organisation_id: UUID, school_id: UUID) -> Row | None:
        """None for a school of another organisation, exactly like a school that does not exist."""


class OwnOrganisation(Protocol):
    """What a school may read about its own organisation, on its own connection."""
    def of_school(self, school_id: UUID) -> tuple[Row, Policy] | None: ...


class SchoolCounts(Protocol):
    """The pupils of several schools, class by class, each in its own active year."""
    def of(self, schools: list[Row]) -> list[SchoolFigures]:
        """One answer per school, in the same order. A school that cannot be read is said so: it never stops the others."""


class SchoolAccounts(Protocol):
    """The money of several schools, each in its own active year."""
    def of(self, schools: list[Row]) -> list[SchoolMoney]:
        """One answer per school, in the same order; one that cannot be read never stops the others."""


class SchoolPalmares(Protocol):
    """What the palmarès of several schools reads, each in its own active year (None when it has none)."""
    def each(self, schools: list[Row], read: Callable[[Row, HonoursReader, Row | None], T], unreadable: Callable[[Row], T]) -> list[T]:
        """One answer per school, in the same order; one that cannot be read answers `unreadable` and never stops the others."""


class SchoolRollCalls(Protocol):
    """The calls of several schools in one month, class by class, each in its own active year."""
    def of(self, schools: list[Row], month: Month) -> list[SchoolCalls]:
        """One answer per school, in the same order; one that cannot be read never stops the others."""


class YearBook(Protocol):
    """The school years of ONE school. Read only."""
    honours: HonoursReader

    def years(self) -> tuple[SchoolYear | None, list[SchoolYear]]:
        """The active one (None when there is none), then every year that was opened."""

    def levels(self, year_id: UUID, *, other: UUID, until: date) -> list[LevelCount]:
        """Level by level; `other` is the year it is compared with, `until` the day the dropouts are counted to."""


class SchoolYears(Protocol):
    """The school years of several schools."""
    def each(self, schools: list[Row], read: Callable[[Row, YearBook], T], unreadable: Callable[[Row], T]) -> list[T]:
        """One answer per school, in the same order; one that cannot be read answers `unreadable` and never stops the others."""


class SchoolWorks(Protocol):
    """What several schools did in EduSync this year, each in its own active year."""
    def of(self, schools: list[Row], today: date) -> list[SchoolWork]:
        """One answer per school, in the same order; one that cannot be read never stops the others. No pupil is named."""


class SchoolPupils(Protocol):
    """The pupils of ONE school in its active year. Read only: nothing here can write."""
    def of_class(self, class_id: UUID) -> list[Pupil]: ...
    def named(self, words: str, limit: int) -> list[Pupil]: ...
    def one(self, student_id: UUID) -> Pupil | None: ...
    def guardians(self, student_id: UUID) -> list[Guardian]: ...
    def file(self, pupil: Pupil) -> ChildFile: ...


class SchoolDoors(Protocol):
    def enter(self, school_id: UUID) -> AbstractContextManager[SchoolPupils]:
        """On the school's own connection, under its own row-level rules."""
