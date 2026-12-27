"""The phone that accepted the notifications, and the way it is rung. It belongs to its session: signed out, it is silent."""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol

from edusync.shared.domain.ringing import verdict


class DeviceBook(Protocol):
    def keep_device(self, session_id: str, fingerprint: str, seal: Callable[[str], str]) -> None:
        """seal(device id) → the token, unreadable. The same phone kept by another session moves to this one."""

    def silence_devices(self, session_id: str) -> None: ...


class DeviceHandler:
    def __init__(self, book: DeviceBook, seal: Callable[[str, str], str], fingerprint: Callable[[str], str]):
        self.book, self.seal, self.fingerprint = book, seal, fingerprint

    def accept(self, session_id: str, token: str) -> None:
        self.book.keep_device(session_id, self.fingerprint(token), lambda device_id: self.seal(token, device_id))

    def silence(self, session_id: str) -> None:
        self.book.silence_devices(session_id)


@dataclass(frozen=True, slots=True)
class Call:
    """One notice to ring."""
    notice_id: str
    title: str
    attempts: int
    devices: list[tuple[str, str]]          # (device, sealed token)


class RingQueue(Protocol):
    def settle(self, notice_id: str, state: str, retry_in: int | None = None) -> None: ...
    def device_used(self, device_id: str) -> None: ...
    def forget_device(self, device_id: str, reason: str) -> None: ...


def ring_phones(queue: RingQueue, call: Call, send: Callable[[str, str, str, str], str]) -> None:
    """send(device, its sealed token, notice, title) → SENT, INVALID_TOKEN, RETRYABLE or PERMANENT."""
    outcomes = []
    for device_id, sealed in call.devices:
        outcome = send(device_id, sealed, call.notice_id, call.title)
        outcomes.append(outcome)
        if outcome == "SENT":
            queue.device_used(device_id)
        elif outcome == "INVALID_TOKEN":
            queue.forget_device(device_id, outcome)
    state, retry_in = verdict(outcomes, call.attempts)
    queue.settle(call.notice_id, state, retry_in=retry_in)
