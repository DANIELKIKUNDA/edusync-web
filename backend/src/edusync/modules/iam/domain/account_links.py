"""Single-use account links sent by e-mail: invitation (48 h) and password recovery (30 min) — EMAIL_TRANSACTIONAL_INTEGRATION.md.

* 256 random bits; only the SHA-256 is stored.
* The secret travels in the URL fragment (#invitation=... / #reset=...), never sent to the server in a request line, logs
  or Referer; the page posts it once, then forgets it.
* A new link revokes the previous open one of the same purpose; expired / used / revoked links share one neutral refusal."""
from __future__ import annotations

import hashlib
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta

INVITATION = "INVITATION"
PASSWORD_RESET = "PASSWORD_RESET"
NEUTRAL_REFUSAL = "Lien invalide ou expiré : demandez-en un nouveau."
SECURITY_SUBJECT = "Alerte de sécurité EduSync"
# A platform account opens every school: it is never recovered by e-mail alone. The person is told, not left waiting.
PLATFORM_HELP_SUBJECT = "Mot de passe oublié : votre Manager Système vous aide"
PLATFORM_HELP = ("Vous avez demandé un nouveau mot de passe EduSync. Votre compte donne accès à la plateforme : pour le protéger, "
                 "un Manager Système doit vous envoyer le lien. Contactez-le ; il ouvre votre fiche dans « Équipe » et touche « Envoyer un lien de mot de passe ».")
_ANCHORS = {INVITATION: "invitation", PASSWORD_RESET: "reset"}
TEMPLATES = {INVITATION: "ACCOUNT_INVITATION", PASSWORD_RESET: "ACCOUNT_PASSWORD_RESET"}


def new_secret() -> str:
    return secrets.token_urlsafe(32)


def digest(secret: str) -> str:
    return hashlib.sha256(secret.encode("utf-8")).hexdigest()


def plausible(secret: str | None) -> bool:
    return bool(secret) and len(secret) <= 200


@dataclass(frozen=True, slots=True)
class LinkRules:
    app_url: str
    invitation_hours: int
    reset_minutes: int

    def expires_at(self, purpose: str, now: datetime) -> datetime:
        return now + (timedelta(hours=self.invitation_hours) if purpose == INVITATION else timedelta(minutes=self.reset_minutes))

    def link(self, purpose: str, secret: str) -> str:
        return f"{self.app_url.rstrip('/')}/#{_ANCHORS[purpose]}={secret}"
