"""An organisation: several schools followed together (owner, 2026-12-26). It never owns a school.

A school is created alone and lives alone; it may be attached to one organisation and detached from it, and keeps
everything it has either way. There is no organisation « by default » behind a school."""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, replace
from typing import Any
from uuid import UUID, uuid4

from edusync.modules.platform.domain.school_identity import normalize_phone
from edusync.shared.domain.errors import RuleViolation

PRIVATE, COORDINATION, PUBLIC = "PRIVATE", "COORDINATION", "PUBLIC"
KINDS = {PRIVATE: "Promoteur privé", COORDINATION: "Coordination d’écoles conventionnées", PUBLIC: "Écoles publiques"}
ACTIVE, SUSPENDED = "ACTIVE", "SUSPENDED"
CHANGED_ELSEWHERE = "Une autre personne vient de modifier cette organisation : rechargez la page."


def code_of(number: int) -> str:
    """ORG-000001… generated here, never typed (like the code of a school)."""
    return f"ORG-{number:06d}"


def check_kind(kind: str) -> str:
    if kind not in KINDS:
        raise RuleViolation("Choisissez le type de l’organisation.", 422)
    return kind


def clean_name(name: str | None) -> str:
    value = " ".join((name or "").split())
    if not 2 <= len(value) <= 160:
        raise RuleViolation("Le nom de l’organisation est obligatoire.", 422)
    return value


def clean_reason(reason: str | None) -> str:
    value = (reason or "").strip()
    if len(value) < 5:
        raise RuleViolation("Écrivez le motif en quelques mots.", 422)
    return value[:500]


@dataclass(frozen=True, slots=True)
class Contact:
    name: str | None = None
    phone: str | None = None
    email: str | None = None

    @classmethod
    def typed(cls, data: Mapping[str, Any]) -> "Contact":
        text = lambda key: (data.get(key) or "").strip() or None  # noqa: E731
        try:
            return cls(text("contact_name"), normalize_phone(text("contact_phone")), (text("contact_email") or "").lower() or None)
        except ValueError as exc:
            raise RuleViolation(str(exc), 422) from exc


@dataclass(frozen=True, slots=True)
class Organisation:
    id: UUID
    code: str
    name: str
    kind: str
    contact: Contact
    status: str = ACTIVE
    version: int = 1

    @classmethod
    def founded(cls, *, number: int, name: str, kind: str, contact: Contact) -> "Organisation":
        return cls(uuid4(), code_of(number), clean_name(name), check_kind(kind), contact)

    @property
    def open(self) -> bool:
        return self.status == ACTIVE

    def _as_read(self, version: int) -> None:
        if version != self.version:
            raise RuleViolation(CHANGED_ELSEWHERE)

    def described(self, *, name: str, kind: str, contact: Contact, version: int) -> "Organisation":
        self._as_read(version)
        return replace(self, name=clean_name(name), kind=check_kind(kind), contact=contact, version=self.version + 1)

    def suspended(self) -> "Organisation":
        """Nobody enters its space any more; its schools do not notice anything."""
        if not self.open:
            raise RuleViolation("Cette organisation est déjà suspendue.")
        return replace(self, status=SUSPENDED, version=self.version + 1)

    def reopened(self) -> "Organisation":
        if self.open:
            raise RuleViolation("Cette organisation est déjà en service.")
        return replace(self, status=ACTIVE, version=self.version + 1)
