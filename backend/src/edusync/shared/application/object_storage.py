"""Where the bytes are kept, whoever keeps them (port)."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol


class ObjectStorageError(RuntimeError):
    """Storage unavailable or refused the operation. Callers map it to a user-facing 503, never a 500 trace."""


@dataclass(frozen=True, slots=True)
class StoredObject:
    key: str
    sha256: str
    byte_size: int
    content_type: str


class ObjectStoragePort(Protocol):
    def ensure_bucket(self) -> None: ...
    def put(self, key: str, data: bytes, *, content_type: str, metadata: dict[str, str] | None = None) -> StoredObject: ...
    def get(self, key: str) -> bytes: ...
    def exists(self, key: str) -> bool: ...
    def delete(self, key: str) -> None: ...
