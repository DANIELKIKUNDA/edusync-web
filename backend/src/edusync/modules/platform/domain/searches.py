"""What the platform may look for among the schools and among the accounts."""
from __future__ import annotations

import re
from dataclasses import dataclass
from uuid import UUID

from edusync.modules.platform.domain.readiness import CONFIG_STATES
from edusync.shared.domain.errors import RuleViolation

SCHOOL_STATUSES = ("ACTIVE", "SUSPENDED", "DISABLED")
SORTS = ("name", "created", "status")
SCOPES = ("PLATFORM", "SCHOOL")
ACCOUNT_STATUSES = ("ACTIVE", "PENDING", "SUSPENDED", "DISABLED")
MAX_TERMS = 5


def words(q: str | None) -> tuple[str, ...]:
    """Every typed word must appear, in any order; accents, case and punctuation do not count."""
    return tuple(w for w in re.split(r"[\s\-'’.,;:/]+", q or "") if w)[:MAX_TERMS]


def page_size(limit: int) -> int:
    return max(1, min(limit, 100))


@dataclass(frozen=True, slots=True)
class SchoolSearch:
    q: str | None = None
    status: str | None = None
    config: str | None = None
    needs_admin: bool = False          # « écoles actives sans administrateur » of the dashboard
    sort: str = "name"

    def __post_init__(self):
        for value, known, refusal in ((self.status, SCHOOL_STATUSES, "Statut inconnu"), (self.config, CONFIG_STATES, "État de configuration inconnu"), (self.sort or "?", SORTS, "Tri inconnu")):
            if value and value not in known:
                raise RuleViolation(refusal, 422)

    @property
    def words(self) -> tuple[str, ...]:
        return words((self.q or "").strip()[:80])


@dataclass(frozen=True, slots=True)
class AccountSearch:
    """scope: PLATFORM = holds a platform role, SCHOOL = active member of a school (an account may be both)."""
    q: str | None = None
    scope: str | None = None
    status: str | None = None
    school_id: UUID | None = None
    role: str | None = None
    active_only: bool = False          # « Accès actifs » of the dashboard

    def __post_init__(self):
        if (self.scope and self.scope not in SCOPES) or (self.status and self.status not in ACCOUNT_STATUSES) or (self.role and not re.fullmatch(r"[A-Z0-9_]{2,64}", self.role)):
            raise RuleViolation("Filtre inconnu", 422)
        if self.q and len(self.q) > 80:
            raise RuleViolation("Recherche trop longue", 422)

    @property
    def words(self) -> tuple[str, ...]:
        return words(self.q)


def scope_of(on_platform: object, in_a_school: object) -> str:
    return {(True, True): "BOTH", (True, False): "PLATFORM", (False, True): "SCHOOL"}.get((bool(on_platform), bool(in_a_school)), "NONE")
