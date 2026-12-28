"""Renewing the session of a device: open, being replaced elsewhere, or refused with its cause."""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from edusync.modules.iam.domain.session_refusal import Refusal, ended, refusal_of
from edusync.modules.iam.ports.session_renewal import SessionShelf


@dataclass(frozen=True, slots=True)
class Renewal:
    session: Mapping[str, Any] | None = None
    refusal: Refusal | None = None
    replayed: bool = False


class SessionRenewal:
    def __init__(self, shelf: SessionShelf):
        self._shelf = shelf

    def examine(self, digest: str) -> Renewal:
        session = self._shelf.open_session(digest)
        if session is not None:
            refusal = refusal_of(self._shelf.facts(session))
            return Renewal(refusal=refusal) if refusal else Renewal(session=session)
        if self._shelf.replayed(digest):
            return Renewal(replayed=True)
        return Renewal(refusal=self.why_ended(digest))

    def why_ended(self, digest: str) -> Refusal:
        known, reason = self._shelf.ended_reason(digest)
        return ended(reason, known=known)
