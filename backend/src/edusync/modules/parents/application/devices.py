"""The phone of the parent that accepted the notifications. It belongs to its session: signed out, it is silent."""
from __future__ import annotations

from collections.abc import Callable

from edusync.modules.parents.ports.gate import DeviceBook


class DeviceHandler:
    def __init__(self, book: DeviceBook, seal: Callable[[str, str], str], fingerprint: Callable[[str], str]):
        self.book, self.seal, self.fingerprint = book, seal, fingerprint

    def accept(self, session_id: str, token: str) -> None:
        self.book.keep_device(session_id, self.fingerprint(token), lambda device_id: self.seal(token, device_id))

    def silence(self, session_id: str) -> None:
        self.book.silence_devices(session_id)
