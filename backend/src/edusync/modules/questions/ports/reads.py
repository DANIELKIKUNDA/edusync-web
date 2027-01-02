"""What the engine reads. Every figure comes from the query of the screen that already shows it: none is computed here."""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import date
from typing import Any, Protocol

from edusync.modules.questions.domain.answer_people import Person
from edusync.modules.questions.domain.phrasing import Saying
from edusync.modules.questions.domain.question import Fee, SchoolClass


class SchoolReads(Protocol):
    """Each read applies the scope of the person who asks (whole school, section, class)."""

    def today(self) -> date: ...
    def sayings(self) -> tuple[Saying, ...]:
        """What the platform taught the engine."""
    def year(self) -> tuple[date, date] | None: ...
    def year_id(self) -> str | None: ...
    def classes(self, right: str) -> tuple[SchoolClass, ...]: ...
    def whole_school(self, right: str) -> bool: ...
    def fees(self) -> tuple[Fee, ...]: ...
    def due(self, currency: str, fee_id: str | None, period_order: int | None) -> Mapping[str, Any]:
        """« Qui n’a pas payé ? »: classes, and pupils who owe."""
    def received(self, start: date, end: date, fee: str | None) -> Mapping[str, Any]: ...
    def received_by_fee(self, start: date, end: date) -> Sequence[Mapping[str, Any]]:
        """[{currency, fee, amount}]: the same money, fee by fee."""
    def setup(self) -> Sequence[tuple[str, str, str, str]]:
        """« Mise en service »: (code, label, state, detail)."""
    def staff(self) -> Mapping[str | None, int]:
        """People in service, by category; None: all of them."""
    def low_stock(self) -> tuple[Sequence[Mapping[str, Any]], int]: ...
    def spent(self, start: date, end: date) -> Mapping[str, Any]: ...
    def roster(self) -> Sequence[Person]:
        """The pupils at the school today, one by one, in the classes of the headcounts."""
    def headcounts(self) -> Sequence[Any]: ...
    def headcounts_then(self, start: date, end: date) -> Sequence[Mapping[str, Any]]:
        """By class: pupils enrolled between the two days (joined), and at the school on the last one (there), with _f and _m."""
    def absences(self, start: date, end: date) -> Mapping[str, Any]: ...
    def charges(self, student_id: str) -> Sequence[Mapping[str, Any]] | None:
        """The charges of the pupil's own record; None when this person may not see it."""
    def pupils(self, word: str) -> Sequence[Mapping[str, Any]]: ...
