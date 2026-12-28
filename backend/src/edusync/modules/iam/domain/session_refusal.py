"""Why EduSync refuses to renew a session (owner, 2026-12-28: « EduSync doit toujours s'ouvrir »).

One 401 used to cover everything, so an application that merely lost its cookie was treated like a dismissed member. The
refusal now carries its cause, for its holder only: a cause is told to the browser that presents the session's own secret.
Nothing here opens a session: a cause explains a refusal, it never softens it."""
from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum


class RefusalCode(StrEnum):
    COOKIE_MISSING = "COOKIE_MISSING"
    SESSION_NOT_FOUND = "SESSION_NOT_FOUND"
    SESSION_REVOKED = "SESSION_REVOKED"
    PASSWORD_CHANGED = "PASSWORD_CHANGED"
    ACCOUNT_DISABLED = "ACCOUNT_DISABLED"
    ACCESS_CHANGED = "ACCESS_CHANGED"
    SCHOOL_SUSPENDED = "SCHOOL_SUSPENDED"
    MFA_REQUIRED = "MFA_REQUIRED"


@dataclass(frozen=True, slots=True)
class Refusal:
    code: RefusalCode
    recorded_reason: str | None = None

    @property
    def confirmed(self) -> bool:
        """Somebody withdrew the access. A lost cookie, an unknown or outdated session proves nothing of the kind."""
        return self.code not in (RefusalCode.COOKIE_MISSING, RefusalCode.SESSION_NOT_FOUND)


# Ended by nobody's decision against the person: too old, or replaced by a later sign-in of the same person in this browser.
_OUTDATED = frozenset({"IDLE_TIMEOUT", "ABSOLUTE_EXPIRY", "REPLACED_IN_BROWSER", "CONTEXT_SWITCH"})
_WITHDRAWN = {
    "PASSWORD_CHANGED": RefusalCode.PASSWORD_CHANGED, "PASSWORD_RESET": RefusalCode.PASSWORD_CHANGED, "ACCESS_RESET": RefusalCode.PASSWORD_CHANGED,
    "PLATFORM_ACCOUNT_SUSPENDED": RefusalCode.ACCOUNT_DISABLED, "SCHOOL_SUSPENDED": RefusalCode.SCHOOL_SUSPENDED, "MFA_RESET": RefusalCode.MFA_REQUIRED,
    "EMAIL_CHANGED": RefusalCode.ACCESS_CHANGED, "MEMBER_DEACTIVATED": RefusalCode.ACCESS_CHANGED, "ORGANISATION_MEMBER_WITHDRAWN": RefusalCode.ACCESS_CHANGED,
    "PLATFORM_ROLE_REVOKED": RefusalCode.ACCESS_CHANGED, "PLATFORM_ACCESS_REVOKED": RefusalCode.ACCESS_CHANGED, "PLATFORM_ADMIN_REVOKED": RefusalCode.ACCESS_CHANGED,
}


@dataclass(frozen=True, slots=True)
class SessionFacts:
    """What the server knows of the session a browser presents."""

    account_active: bool
    account_unchanged: bool
    access_open: bool
    school_open: bool
    second_factor_passed: bool


def missing_cookie() -> Refusal:
    return Refusal(RefusalCode.COOKIE_MISSING)


def ended(recorded_reason: str | None, *, known: bool) -> Refusal:
    """The presented session is no longer open: `known` tells whether the server still remembers it."""
    if not known or recorded_reason in _OUTDATED:
        return Refusal(RefusalCode.SESSION_NOT_FOUND, recorded_reason)
    return Refusal(_WITHDRAWN.get(recorded_reason or "", RefusalCode.SESSION_REVOKED), recorded_reason)


def account_refusal(*, active: bool, unchanged: bool) -> Refusal | None:
    if not active:
        return Refusal(RefusalCode.ACCOUNT_DISABLED)
    return None if unchanged else Refusal(RefusalCode.ACCESS_CHANGED)


def refusal_of(facts: SessionFacts) -> Refusal | None:
    """An open session is still refused when what it relies on is gone; None renews it."""
    if account := account_refusal(active=facts.account_active, unchanged=facts.account_unchanged):
        return account
    if not facts.access_open:
        return Refusal(RefusalCode.ACCESS_CHANGED)
    if not facts.school_open:
        return Refusal(RefusalCode.SCHOOL_SUSPENDED)
    if not facts.second_factor_passed:
        return Refusal(RefusalCode.MFA_REQUIRED)
    return None
