"""Platform second factor (option B): challenge, enrolment, verification, recovery, recent confirmation.

Everything runs inside the caller's transaction. Callers record failures in a transaction that commits before they answer,
so an attempt counter or an audit row is never rolled back by the refusal itself."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any
from uuid import UUID

from edusync.modules.iam.domain.second_factor import Challenge, FactorRules
from edusync.modules.iam.ports.second_factor import Authenticator, FactorBook


@dataclass(slots=True)
class SecondFactor:
    book: FactorBook
    device: Authenticator
    rules: FactorRules

    def enrolled(self, user_id: UUID) -> bool:
        return self.book.active(user_id) is not None

    def mfa_needed(self, user_id: UUID) -> bool:
        return self.rules.asked_on_platform(self.enrolled(user_id))

    def mfa_required_everywhere(self, user_id: UUID) -> bool:
        return self.rules.asked_everywhere(self.enrolled(user_id), self.book.platform_member(user_id))

    def security_audit(self, *, user_id: UUID, action: str, actor_user_id: UUID | None = None, detail: dict[str, Any] | None = None, reason: str | None = None,
                       rejected: bool = False) -> None:
        self.book.trace(user_id=user_id, actor_user_id=actor_user_id or user_id, action=action, rejected=rejected, reason=reason, detail=detail or {})

    # --- intermediate challenge ------------------------------------------------------------------------------------
    def create_challenge(self, *, user_id: UUID, user_version: int, purpose: str, scope: str = "PLATFORM", school_id: UUID | None = None,
                         membership_id: UUID | None = None, organisation_id: UUID | None = None) -> str:
        """One live challenge per account: a new password step supersedes the previous one."""
        token, digest = self.device.new_challenge()
        self.book.end_challenges(user_id)
        self.book.open_challenge(user_id=user_id, purpose=purpose, digest=digest, user_version=int(user_version), seconds=self.rules.challenge_seconds, scope=scope,
                                 school_id=school_id, membership_id=membership_id, organisation_id=organisation_id)
        return token

    def load_challenge(self, token: str, purpose: str) -> Challenge | None:
        return self.book.usable_challenge(self.device.challenge_digest(token), purpose, self.rules.max_attempts)

    def challenge_refusal(self, token: str, purpose: str) -> str:
        return self.rules.refusal(self.book.challenge_state(self.device.challenge_digest(token)), purpose)

    def record_failed_attempt(self, challenge: Challenge) -> int:
        return self.book.count_attempt(challenge.id)

    def consume_challenge(self, challenge: Challenge) -> None:
        self.book.consume_challenge(challenge.id)

    # --- enrolment ---------------------------------------------------------------------------------------------------
    def start_enrollment(self, *, user_id: UUID, account: str) -> dict[str, str]:
        """New pending secret, returned once, to the account owner, during enrolment only."""
        if self.enrolled(user_id):
            raise ValueError("ALREADY_ENROLLED")
        sealed, shown_once = self.device.new_secret(user_id, account)
        self.book.restart_enrollment(user_id, sealed)
        return shown_once

    def confirm_enrollment(self, *, user_id: UUID, code: str, diag: dict[str, Any] | None = None) -> list[str] | None:
        """Activates the pending factor when the first code is valid; returns the recovery codes (shown once).
        `diag` receives the reason of a refusal for the server log."""
        pending = self.book.pending(user_id)
        step = self._step(user_id, pending, code, 0, diag, missing="missing_pending")
        if step is None:
            return None
        self.book.activate(pending["id"], step)
        return self._new_recovery_codes(user_id, pending["id"])

    # --- verification ------------------------------------------------------------------------------------------------
    def verify_totp(self, *, user_id: UUID, code: str, diag: dict[str, Any] | None = None) -> bool:
        factor = self.book.active(user_id, lock=True)
        step = self._step(user_id, factor, code, int(factor["last_used_step"]) if factor else 0, diag, missing="missing_factor")
        return step is not None and self.book.advance(factor["id"], step)

    def _step(self, user_id, factor, code, last_step, diag, *, missing) -> int | None:
        diag = {} if diag is None else diag
        if factor is None:
            diag["reason"] = missing
            return None
        step = self.device.match(user_id, factor["secret_ciphertext"], code, last_step)
        if step is None:
            diag["reason"], diag["offset_steps"] = self.device.diagnose(user_id, factor["secret_ciphertext"], code, last_step)
        return step

    def use_recovery_code(self, *, user_id: UUID, code: str) -> int | None:
        """Consumes a matching recovery code; returns how many remain, or None when no usable code matches."""
        if not self.enrolled(user_id):
            return None
        codes = self.book.unused_recovery_codes(user_id)
        matched = [c["id"] for c in codes if self.device.recovery_matches(code, c["code_hash"])]      # every code compared, whatever the match
        return len(codes) - 1 if matched and self.book.use_recovery_code(matched[0]) else None

    def regenerate_recovery_codes(self, *, user_id: UUID) -> list[str] | None:
        factor = self.book.active(user_id)
        return None if factor is None else self._new_recovery_codes(user_id, factor["id"])

    def _new_recovery_codes(self, user_id: UUID, factor_id: UUID) -> list[str]:
        codes = self.device.new_recovery_codes()
        self.book.replace_recovery_codes(user_id, factor_id, list(codes.values()))
        return list(codes)

    def status(self, user_id: UUID) -> dict[str, Any]:
        factor = self.book.active(user_id)
        return {"enrolled": factor is not None, "method": "TOTP" if factor else None, "confirmed_at": factor["confirmed_at"] if factor else None,
                "recovery_codes_remaining": self.book.recovery_codes_left(user_id) if factor else 0}

    def reset(self, *, user_id: UUID, reason: str) -> dict[str, int]:
        """Removes the factor of an account (another Manager, audited by the caller): the next sign-in enrols again."""
        removed = self.book.remove_all(user_id, reason)
        self.book.end_challenges(user_id)
        return removed

    # --- step-up (recent confirmation of a code) --------------------------------------------------------------------
    def mark_step_up(self, session_id: UUID) -> None:
        self.book.mark_step_up(session_id)

    def recent_step_up(self, session_id: UUID) -> bool:
        return self.book.recent_step_up(session_id, self.rules.step_up_seconds)

    def notify_security(self, *, user_id: UUID, title: str, body: str) -> None:
        self.book.tell(user_id, title, body)
