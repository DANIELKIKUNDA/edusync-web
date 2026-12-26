from __future__ import annotations

from typing import Protocol


class OutsideWatchman(Protocol):
    """A service outside our server: it warns the owner by itself when it stops hearing from us."""

    def all_is_well(self) -> None: ...
    def in_trouble(self, message: str) -> None: ...
