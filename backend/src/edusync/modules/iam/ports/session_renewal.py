"""The sessions of the devices, and the place where refusals are counted."""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Protocol

from edusync.modules.iam.domain.session_refusal import Refusal, SessionFacts


class SessionShelf(Protocol):
    def open_session(self, digest: str) -> Mapping[str, Any] | None:
        """The open session holding this secret, locked."""

    def replayed(self, digest: str) -> bool:
        """The secret was replaced meanwhile and its session is still open."""

    def ended_reason(self, digest: str) -> tuple[bool, str | None]:
        """Whether the server remembers a closed session with this secret, and the reason it wrote down."""

    def facts(self, session: Mapping[str, Any]) -> SessionFacts: ...


class RefusalJournal(Protocol):
    def note(self, refusal: Refusal) -> None:
        """Counts a refusal by cause: neither person, secret nor address. Never breaks the answer."""
