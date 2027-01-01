"""What the training of the engine needs: the names of a school (to hide them), and the notebook of the platform."""
from __future__ import annotations

from collections.abc import Collection, Mapping, Sequence
from typing import Any, Protocol
from uuid import UUID

from edusync.modules.questions.domain.phrasing import Saying
from edusync.modules.questions.domain.training import Heard


class Names(Protocol):
    def of_the_school(self) -> Collection[str]:
        """Every word of the names of its pupils, families and staff."""


class Notes(Protocol):
    def note(self, heard: Heard, kept_days: int) -> None:
        """Counts it again when it is already there, and forgets what nobody has asked for `kept_days`."""


class Notebook(Protocol):
    def teach(self, saying: Saying, by: UUID) -> UUID | None:
        """None: these words already have a meaning."""
    def withdraw(self, saying_id: UUID, by: UUID) -> Saying | None: ...
    def settle(self, heard_id: UUID, state: str) -> str | None:
        """Its words; None when it is no longer waiting."""


class NotebookReads(Protocol):
    def waiting(self) -> Sequence[Mapping[str, Any]]: ...
    def taught(self) -> Sequence[Mapping[str, Any]]: ...
    def sayings(self) -> tuple[Saying, ...]: ...
