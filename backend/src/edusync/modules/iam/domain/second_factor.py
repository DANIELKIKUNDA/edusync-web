"""The second factor of an account: when it is asked, what a challenge is worth, what the owner is told."""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any
from uuid import UUID


class MfaSecretUnreadable(Exception):
    """The stored secret cannot be decrypted (EDUSYNC_MFA_ENCRYPTION_KEY changed or differs between processes)."""


@dataclass(frozen=True)
class Challenge:
    id: str
    user_id: UUID
    purpose: str
    attempts: int
    scope: str = "PLATFORM"
    school_id: UUID | None = None
    membership_id: UUID | None = None
    organisation_id: UUID | None = None


@dataclass(frozen=True, slots=True)
class FactorRules:
    platform_required: bool
    challenge_seconds: int
    max_attempts: int
    step_up_seconds: int

    def asked_on_platform(self, has_factor: bool) -> bool:
        """Required by policy, or by the account itself once it has a confirmed factor."""
        return self.platform_required or has_factor

    def asked_everywhere(self, has_factor: bool, platform_member: bool) -> bool:
        """Owner decision 2026-10-13: an account that has a second factor, or a platform role (policy on), gives the code
        in every space it opens, school spaces included. Ordinary school accounts are not concerned (option B)."""
        return has_factor or (self.platform_required and platform_member)

    def refusal(self, challenge: Mapping[str, Any] | None, purpose: str) -> str:
        """Why a step token is not usable, for the server log only."""
        if challenge is None:
            return "unknown"
        for refused, why in ((challenge["purpose"] != purpose, "wrong_purpose"), (challenge["consumed"], "consumed"), (challenge["expired"], "expired"),
                             (int(challenge["attempts"]) >= self.max_attempts, "attempts_exhausted")):
            if refused:
                return why
        return "ok" if challenge["account_ok"] else "account_changed"
