"""The free trials: writing side and reading side."""
from __future__ import annotations

from collections.abc import Collection, Mapping, Sequence
from typing import Any, Protocol
from uuid import UUID

from edusync.modules.subscriptions.domain.trial import Trial


class TrialBook(Protocol):
    def begin(self, school_id: UUID, trial: Trial) -> None:
        """A school has one trial in its life: a second one changes nothing."""


class TrialReads(Protocol):
    def of(self, school_id: UUID) -> Trial | None: ...
    def modules(self, school_id: UUID) -> Collection[str]: ...
    def all(self) -> Sequence[Mapping[str, Any]]:
        """Each school in trial: school_id, name, trial, modules, phone."""
