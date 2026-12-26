"""Announcements of the platform: who is targeted, how many people it reaches, when it may leave. Pure rules."""
from __future__ import annotations

import re
from collections.abc import Collection, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any
from uuid import UUID, uuid4

from edusync.shared.domain.errors import RuleViolation

MAX_RECIPIENTS = 50_000
INDIVIDUAL = ("SCHOOL_USER", "PLATFORM_USER")
NO_RECIPIENT = "Aucun destinataire ne correspond actuellement à cette cible."
SEVERITIES = ("INFO", "WARNING", "CRITICAL")
STATUSES = ("ACTIVE", "EXPIRED")
_INTERNAL = re.compile(r"^/[A-Za-z0-9/_?=&.-]*$")


@dataclass(frozen=True, slots=True)
class Target:
    type: str
    school_ids: tuple[UUID, ...] = ()
    role_code: str | None = None
    user_id: UUID | None = None

    def __post_init__(self):
        if self.type in ("SCHOOL_ROLE", "PLATFORM_ROLE") and not self.role_code:
            raise RuleViolation("Rôle cible obligatoire", 422)
        if self.type == "PLATFORM_USER" and not self.user_id:
            raise RuleViolation("Compte cible obligatoire", 422)

    @property
    def mass(self) -> bool:
        return self.type not in INDIVIDUAL

    @property
    def school(self) -> UUID | None:
        """The one school of a member's message."""
        return self.school_ids[0] if self.type == "SCHOOL_USER" else None

    def check(self) -> None:
        if self.type == "SCHOOLS" and not self.school_ids:
            raise RuleViolation("Choisissez au moins une école", 422)
        if self.type == "SCHOOL_USER" and (len(self.school_ids) != 1 or not self.user_id):
            raise RuleViolation("Indiquez l’école et le membre ciblés", 422)

    def check_schools(self, active: Collection[UUID]) -> None:
        if len(active) != len(set(self.school_ids)):
            raise RuleViolation("Toutes les écoles ciblées doivent exister et être actives", 422)

    def as_json(self) -> dict[str, Any]:
        return {"type": self.type, "school_ids": [str(s) for s in self.school_ids], "role_code": self.role_code, "user_id": str(self.user_id) if self.user_id else None}


@dataclass(frozen=True, slots=True)
class Reader:
    """One delivery = one account in one space: a member of several schools reads it in each school space."""
    user_id: UUID
    school_id: UUID | None


@dataclass(frozen=True, slots=True)
class Audience:
    readers: tuple[Reader, ...]

    def __post_init__(self):
        if not self.readers:
            raise EmptyAudience()
        if len(self.readers) > MAX_RECIPIENTS:
            raise RuleViolation(f"Trop de destinataires ({len(self.readers)}) : {MAX_RECIPIENTS} au maximum par campagne", 422)

    @property
    def figures(self) -> dict[str, int]:
        return {"deliveries": len(self.readers), "people": len({r.user_id for r in self.readers}), "schools": len({r.school_id for r in self.readers if r.school_id})}

    def check_confirmed(self, confirmed: int | None) -> None:
        """The send never reaches MORE deliveries than the sender confirmed after the preview."""
        if confirmed is not None and len(self.readers) > confirmed:
            raise AudienceChanged(self.figures)


class EmptyAudience(RuleViolation):
    def __init__(self):
        super().__init__(NO_RECIPIENT, 422)


class AudienceChanged(Exception):
    def __init__(self, audience: dict[str, int]):
        super().__init__("audience changed")
        self.audience = audience


@dataclass(frozen=True, slots=True)
class Campaign:
    title: str
    body: str
    severity: str
    target: Target
    link_path: str | None = None
    expires_at: datetime | None = None
    confirmed_recipients: int | None = None
    id: UUID = field(default_factory=uuid4)

    def check(self, now: datetime) -> None:
        if self.link_path and (not _INTERNAL.match(self.link_path) or self.link_path.startswith("//")):
            raise RuleViolation("Lien interne uniquement (chemin relatif commençant par /)", 422)
        if self.expires_at and self.expires_at <= now:
            raise RuleViolation("La date d’expiration doit être dans le futur", 422)
        if self.target.mass and self.confirmed_recipients is None:
            raise RuleViolation("Aperçu obligatoire avant une diffusion : confirmez le nombre de destinataires.", 422)


@dataclass(frozen=True, slots=True)
class HistoryFilters:
    """Search on the title or the author, accents and case ignored."""
    q: str | None = None
    severity: str | None = None
    target: str | None = None
    status: str | None = None
    author: UUID | None = None
    date_from: datetime | None = None
    date_to: datetime | None = None

    def __post_init__(self):
        if (self.severity and self.severity not in SEVERITIES) or (self.status and self.status not in STATUSES) \
                or (self.target and not re.fullmatch(r"[A-Z_]{3,24}", self.target)) or (self.q and len(self.q) > 80):
            raise RuleViolation("Filtre inconnu", 422)

    @property
    def words(self) -> Sequence[str]:
        return [w for w in re.split(r"[\s\-'’.,;:/]+", (self.q or "").strip()) if w][:5]
