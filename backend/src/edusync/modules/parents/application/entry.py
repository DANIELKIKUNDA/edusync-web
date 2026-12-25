"""The parent enters: first time with the code of the school, then with his password."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

from edusync.modules.parents.domain.access import AccountExists, CodeRefused, check_password, code_digits, phone_of
from edusync.modules.parents.ports.gate import Account, ParentGate


class Secrets(Protocol):
    def fingerprint(self, phone: str, code: str) -> str: ...
    def hash(self, password: str) -> str: ...
    def matches(self, password: str, encoded: str | None) -> bool:
        """The same time is spent when there is no account."""


@dataclass(frozen=True, slots=True)
class Activate:
    phone: str
    code: str
    password: str
    forget_old: bool = False            # the parent forgot the password of an account that exists


@dataclass(frozen=True, slots=True)
class SignIn:
    phone: str
    password: str


class EntryHandler:
    def __init__(self, gate: ParentGate, secrets: Secrets, now: datetime):
        self.gate, self.secrets, self.now = gate, secrets, now

    def activate(self, c: Activate) -> Account:
        phone = phone_of(c.phone)
        if phone is None:
            raise CodeRefused
        mark = self.secrets.fingerprint(phone, code_digits(c.code))
        code = next((w for w in self.gate.waiting_codes(phone) if w.opens(mark, self.now)), None)
        if code is None:
            raise CodeRefused
        account = self.gate.account(phone)
        if account is None:
            check_password(c.password, phone)
        elif c.forget_old:
            # A code proves the family of ONE school. A new password chosen with it closes the other schools until their
            # own code: a paper lost at one school never opens the children of another.
            check_password(c.password, phone)
        elif not self.secrets.matches(c.password, account.password_hash):
            raise AccountExists
        if not self.gate.use_code(code.id):
            raise CodeRefused
        if account is None:
            account = self.gate.create_account(phone, code.full_name, self.secrets.hash(c.password))
        elif c.forget_old:
            self.gate.withdraw_links(account.id, "PASSWORD_FORGOTTEN")
            account = self.gate.change_password(account.id, self.secrets.hash(c.password))
        self.gate.link(account.id, code.school_id, code.guardian_id)
        return account

    def sign_in(self, c: SignIn) -> Account | None:
        phone = phone_of(c.phone)
        account = self.gate.account(phone) if phone else None
        return account if self.secrets.matches(c.password, account.password_hash if account else None) else None

    def change_password(self, account: Account, current: str, new: str) -> Account:
        if not self.secrets.matches(current, account.password_hash):
            raise ValueError("Le mot de passe actuel n’est pas le bon.")
        return self.gate.change_password(account.id, self.secrets.hash(check_password(new, account.phone)))
