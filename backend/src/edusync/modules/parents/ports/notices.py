"""The notices of the parents: the facts to tell (worker), the letter box (parent), the sendings (school)."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any, Protocol

from edusync.modules.parents.domain.notices import Words


@dataclass(frozen=True, slots=True)
class Reader:
    school_id: str
    guardian_id: str
    student_id: str
    child: str


@dataclass(frozen=True, slots=True)
class Fact:
    """Something that happened to a pupil whose parent has the portal, opened by the school."""
    kind: str
    to: Reader
    source_key: str
    facts: dict[str, Any]


@dataclass(frozen=True, slots=True)
class Push:
    notice_id: str
    kind: str
    school: str
    attempts: int
    devices: list[tuple[str, str]]          # (device, sealed token)


class NoticeSource(Protocol):
    def now(self) -> datetime: ...
    def seen_until(self, source: str) -> datetime | None: ...
    def remember(self, source: str, until: datetime) -> None: ...
    def fresh(self, source: str, since: datetime, until: datetime) -> list[Fact]: ...
    def write(self, fact: Fact, words: Words) -> None:
        """Once per fact and per parent."""


class PushQueue(Protocol):
    def take(self) -> Push | None:
        """The oldest notice due, held for a moment so that no other worker sends it too."""

    def settle(self, notice_id: str, state: str, retry_in: int | None = None) -> None: ...
    def device_used(self, device_id: str) -> None: ...
    def forget_device(self, device_id: str, reason: str) -> None: ...


class Audience(Protocol):
    def households(self, class_ids: list[str]) -> tuple[list[Reader], int]:
        """Each parent who entered the portal, once whatever his number of children there; and the pupils nobody can be told about."""


class SentMail(Audience, Protocol):
    def sent(self, sections: list[str] | None) -> list[dict]: ...


class SchoolMail(Audience, Protocol):
    def readers(self, class_id: str, student_ids: list[str]) -> list[Reader]:
        """The parents who have entered the portal, for these pupils."""

    def send(self, kind: str, to: Reader, words: Words, source_key: str) -> None: ...
    def send_all(self, kind: str, to: list[Reader], words: Words, source_key: str) -> None: ...


class LetterBox(Protocol):
    def letters(self, guardian_id: str) -> list[dict]: ...
    def mark_read(self, guardian_id: str, letter_id: str) -> bool: ...
