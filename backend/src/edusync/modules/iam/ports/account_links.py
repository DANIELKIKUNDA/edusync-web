"""The links given to accounts, and the post that carries them."""
from __future__ import annotations

from datetime import datetime
from typing import Any, Protocol
from uuid import UUID

from edusync.modules.communications.domain.outbound import Message


class TokenBook(Protocol):
    def supersede(self, user_id: UUID, purpose: str) -> None: ...
    def add(self, *, user_id: UUID, purpose: str, digest: str, school_id: UUID | None, membership_id: UUID | None, created_by: UUID | None, expires_at: datetime) -> None: ...
    def open_one(self, digest: str, purpose: str) -> dict[str, Any] | None:
        """Neither used, revoked nor expired; with the account, whether it is active, and the school."""

    def take(self, digest: str, purpose: str) -> dict[str, Any] | None:
        """The same for an active account, locked then marked used: replay-proof."""

    def revoke(self, user_id: UUID, purpose: str, reason: str) -> int: ...
    def identity(self, user_id: UUID) -> dict[str, Any] | None:
        """E-mail and name of an active account."""


class Post(Protocol):
    available: bool

    def request(self, school_id: UUID | None, message: Message) -> dict[str, Any]: ...
