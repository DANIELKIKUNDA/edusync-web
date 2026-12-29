"""A school asks to open its space. Pure rules: what a request must say, and what may still be decided about it."""
from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any
from uuid import UUID, uuid4

from edusync.modules.platform.domain.school_identity import normalize_phone, normalize_province
from edusync.shared.domain.errors import RuleViolation

WAITING, ACCEPTED, REFUSED = "WAITING", "ACCEPTED", "REFUSED"
MAX_WAITING = 300           # beyond, the door closes for a while: a flood never buries the real requests
_EMAIL = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")


def _words(typed: Mapping[str, Any], key: str, missing: str, longest: int) -> str:
    value = " ".join((typed.get(key) or "").split())
    if len(value) < 2:
        raise RuleViolation(missing, 422)
    if len(value) > longest:
        raise RuleViolation("Un des textes est trop long.", 422)
    return value


@dataclass(frozen=True, slots=True)
class Wish:
    """What the person asks for, once cleaned."""
    school_name: str
    province: str
    city: str
    person_name: str
    person_function: str | None
    phone: str
    email: str
    finance: bool
    pedagogy: bool
    parents: bool

    @classmethod
    def typed(cls, t: Mapping[str, Any]) -> Wish:
        name = _words(t, "school_name", "Écrivez le nom de l’école.", 160)
        city = _words(t, "city", "Écrivez la ville de l’école.", 120)
        person = _words(t, "person_name", "Écrivez votre nom.", 160)
        email = (t.get("email") or "").strip().lower()
        if len(email) > 320 or not _EMAIL.fullmatch(email):
            raise RuleViolation("Écrivez une adresse e-mail correcte : l’invitation y sera envoyée.", 422)
        try:
            province, phone = normalize_province(t.get("province")), normalize_phone(t.get("phone"))
        except ValueError as exc:
            raise RuleViolation(str(exc), 422) from exc
        if not province:
            raise RuleViolation("Choisissez la province.", 422)
        if not phone:
            raise RuleViolation("Écrivez votre numéro de téléphone.", 422)
        finance, pedagogy = bool(t.get("finance")), bool(t.get("pedagogy"))
        if not finance and not pedagogy:
            raise RuleViolation("Choisissez au moins Finance ou Pédagogie.", 422)
        return cls(name, province, city, person, " ".join((t.get("person_function") or "").split())[:120] or None, phone, email,
                   finance, pedagogy, bool(t.get("parents")))

    @property
    def usual(self) -> bool:
        """The formula every new school receives; another one needs the right over the modules."""
        return self.finance and not self.pedagogy and not self.parents


@dataclass(slots=True)
class Opening:
    reference: str
    wish: Wish
    id: UUID = field(default_factory=uuid4)
    status: str = WAITING
    refused_reason: str | None = None
    school_id: UUID | None = None

    @classmethod
    def asked(cls, number: int, wish: Wish) -> Opening:
        return cls(f"DEM-{number:06d}", wish)

    def check_waiting(self) -> None:
        if self.status == ACCEPTED:
            raise RuleViolation("Cette école est déjà ouverte.")
        if self.status == REFUSED:
            raise RuleViolation("Cette demande a déjà été refusée.")

    def accept(self, school_id: UUID) -> None:
        self.check_waiting()
        self.status, self.school_id = ACCEPTED, school_id

    def refuse(self, reason: str) -> None:
        self.check_waiting()
        reason = " ".join((reason or "").split())
        if len(reason) < 5:
            raise RuleViolation("Écrivez le motif du refus (5 caractères au moins).", 422)
        self.status, self.refused_reason = REFUSED, reason[:500]


def check_room(waiting: int) -> None:
    if waiting >= MAX_WAITING:
        raise RuleViolation("Nous recevons beaucoup de demandes en ce moment. Écrivez-nous sur WhatsApp.", 429)


# Where the alert on the phone leads.
DESK = "/?demandes=1"


def letter(opening: Opening) -> tuple[str, str]:
    """What the platform's managers receive: (title, text)."""
    w = opening.wish
    return (f"Nouvelle école : {w.school_name}"[:180],
            f"{w.person_name} demande l’ouverture de « {w.school_name} » à {w.city} ({w.province}). Téléphone : {w.phone}. "
            f"Demande {opening.reference}. Ouvrez EduSync, puis Écoles, pour accepter ou refuser.")


WRITE_TO_US = "Pour toute question, écrivez-nous sur WhatsApp : +243 977 712 959."


def refusal(opening: Opening) -> tuple[str, str]:
    """What the person receives when the request is refused: (title, text)."""
    w = opening.wish
    return ("Votre demande sur EduSync",
            f"Nous avons étudié votre demande {opening.reference} pour ouvrir l’espace EduSync de « {w.school_name} », à {w.city}. "
            f"Nous ne pouvons pas l’accepter pour le moment.\nMotif : {opening.refused_reason}\n"
            f"Si la situation change, vous pouvez faire une nouvelle demande. {WRITE_TO_US}")


def welcome(opening: Opening) -> tuple[str, str]:
    """For a person who already has an account, so receives no invitation: (title, text)."""
    w = opening.wish
    return (f"Votre école est ouverte : {w.school_name}"[:180],
            f"Votre demande {opening.reference} est acceptée : l’espace EduSync de « {w.school_name} » est ouvert.\n"
            f"Connectez-vous avec votre adresse e-mail et votre mot de passe habituel, puis choisissez cette école. {WRITE_TO_US}")
