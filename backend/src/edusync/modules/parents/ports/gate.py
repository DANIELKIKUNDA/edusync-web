"""What the door of the parents needs: accounts, sessions, codes and links, whatever the school."""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol

from edusync.modules.parents.domain.access import WaitingCode


@dataclass(frozen=True, slots=True)
class Account:
    id: str
    phone: str
    full_name: str
    password_hash: str
    version: int


@dataclass(frozen=True, slots=True)
class Link:
    """One school where the account answers for a family."""
    school_id: str
    school_name: str
    guardian_id: str
    finance: bool
    pedagogy: bool


@dataclass(frozen=True, slots=True)
class Session:
    id: str
    account: Account


class ParentGate(Protocol):
    def waiting_codes(self, phone: str) -> list[WaitingCode]: ...
    def count_failure(self, phone: str) -> None: ...
    def use_code(self, code_id: str) -> bool:
        """False when somebody used it just before."""

    def account(self, phone: str) -> Account | None: ...
    def create_account(self, phone: str, full_name: str, password_hash: str) -> Account: ...
    def change_password(self, account_id: str, password_hash: str) -> Account:
        """The sessions opened with the old password end."""

    def link(self, account_id: str, school_id: str, guardian_id: str) -> None: ...
    def withdraw_links(self, account_id: str, reason: str) -> None: ...
    def links(self, account_id: str) -> list[Link]:
        """Only the schools in service that have the module."""

    def open_session(self, account: Account, token_hash: str, label: str) -> str: ...
    def session(self, token_hash: str) -> Session | None: ...
    def session_by_id(self, session_id: str) -> Session | None: ...
    def close_session(self, token_hash: str) -> None: ...


class DeviceBook(Protocol):
    def keep_device(self, session_id: str, fingerprint: str, seal: Callable[[str], str]) -> None:
        """seal(device id) → the token, unreadable. The same phone kept by another session moves to this one."""

    def silence_devices(self, session_id: str) -> None: ...
