"""Giving, checking and using the links of an account; the e-mail leaves after the commit."""
from __future__ import annotations

import secrets
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any
from uuid import UUID

from edusync.modules.communications.domain.outbound import Message, Recipient
from edusync.modules.iam.domain import account_links as rules
from edusync.modules.iam.ports.account_links import Post, TokenBook


@dataclass(slots=True)
class AccountLinks:
    tokens: TokenBook
    post: Post
    rules: rules.LinkRules

    def issue(self, *, user_id: UUID, purpose: str, school_id: UUID | None = None, membership_id: UUID | None = None, created_by: UUID | None = None) -> str:
        """New single-use secret (returned once, never stored in clear); the previous open links of this purpose end."""
        self.tokens.supersede(user_id, purpose)
        secret = rules.new_secret()
        self.tokens.add(user_id=user_id, purpose=purpose, digest=rules.digest(secret), school_id=school_id, membership_id=membership_id, created_by=created_by,
                        expires_at=self.rules.expires_at(purpose, datetime.now(timezone.utc)))
        return secret

    def send(self, purpose: str, *, user_id: UUID, email: str, full_name: str | None, school_id: UUID | None = None, membership_id: UUID | None = None,
             created_by: UUID | None = None) -> str:
        """The link by e-mail. The link itself is encrypted at rest until it is sent, then wiped by the worker."""
        secret = self.issue(user_id=user_id, purpose=purpose, school_id=school_id, membership_id=membership_id, created_by=created_by)
        template = rules.TEMPLATES[purpose]
        return self.post.request(None, Message("ACCOUNT", ["EMAIL"], template, [Recipient("USER", user_id, full_name, email=email, user_id=user_id, target_school_id=school_id)],
                                               f"account-link:{rules.digest(secret)[:40]}", created_by, template_code=template,
                                               secrets={user_id: self.rules.link(purpose, secret)}))["id"]

    def peek(self, purpose: str, secret: str) -> dict[str, Any] | None:
        found = self.tokens.open_one(rules.digest(secret), purpose) if rules.plausible(secret) else None
        return found if found and found["active"] else None

    def consume(self, purpose: str, secret: str) -> dict[str, Any] | None:
        """None = expired, used, revoked or unknown."""
        return self.tokens.take(rules.digest(secret), purpose) if rules.plausible(secret) else None

    def revoke_open(self, user_id: UUID, purpose: str, reason: str) -> int:
        return self.tokens.revoke(user_id, purpose, reason)

    def security_alert(self, user_id: UUID, words: str, *, subject: str = rules.SECURITY_SUBJECT) -> str | None:
        """Password or address changed… when e-mail is available and the account has an address. Never blocks."""
        who = self.tokens.identity(user_id) if self.post.available else None
        if not who or not who["email"]:
            return None
        return self.post.request(None, Message("ACCOUNT", ["EMAIL"], words, [Recipient("USER", user_id, who["full_name"], email=who["email"], user_id=user_id)],
                                               f"security-alert:{user_id}:{secrets.token_hex(8)}", user_id, subject=subject, template_code="ACCOUNT_SECURITY_ALERT"))["id"]
