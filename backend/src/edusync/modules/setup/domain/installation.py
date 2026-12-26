"""The first installation: open once, for the operator only."""
from __future__ import annotations

import hmac
from dataclasses import dataclass

from edusync.shared.domain.errors import RuleViolation


class AlreadyInitialised(Exception):
    pass


class EmailTaken(Exception):
    pass


class ManagerRoleMissing(Exception):
    pass


@dataclass(frozen=True, slots=True)
class SetupGate:
    """On the developer's own machine no code is needed; anywhere else the one-time code of the operator is mandatory."""
    protected: bool             # staging / production
    local: bool                 # the request comes from this very machine
    expected_code: str | None = None

    @property
    def code_required(self) -> bool:
        return self.protected or not self.local

    def available(self, completed: bool) -> bool:
        return not completed and (not self.code_required or bool(self.expected_code))

    def check(self, code: str | None) -> None:
        if not self.code_required:
            return
        if not self.expected_code:
            raise RuleViolation("La première installation se fait par l'opérateur sur ce serveur.", 403)
        if not hmac.compare_digest((code or "").encode(), self.expected_code.encode()):
            raise RuleViolation("Code d'installation invalide.", 403)


@dataclass(frozen=True)
class FirstManager:
    email: str
    full_name: str
    password_hash: str
