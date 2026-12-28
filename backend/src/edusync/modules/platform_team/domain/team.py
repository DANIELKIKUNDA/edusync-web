"""Rules of the EduSync platform team: who may give what to whom, and what must never happen.

  * nobody changes their own rights, nor acts on an account holding rights they lack;
  * a right is only delegated by someone who holds it, and a reserved right is never delegated;
  * at least one active Manager système always remains;
  * an individual right completes a role: without an active role it counts for nothing."""
from __future__ import annotations

import re
from collections.abc import Collection, Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any
from uuid import UUID

from edusync.shared.domain.errors import RuleViolation

TEAM_CAP = "platform.collaborators.manage"
MANAGER_ROLE = "MANAGER_SYSTEME"
RECOMMENDED_MANAGERS = 2      # owner decision 2026-10-13: a lost access can always be recovered from the console
MEMBER_STATUS = ("ACTIVE", "PENDING", "SUSPENDED")
NOT_A_MEMBER = "Ce compte n’appartient pas à l’équipe plateforme"
EMAIL_TAKEN = "Un compte EduSync existe déjà avec cette adresse : ajoutez-le comme « Utilisateur existant »."
CODE_TAKEN = "Un rôle plateforme porte déjà ce code."
_CODE = re.compile(r"^[A-Z][A-Z0-9_]{2,63}$")


def role_code(value: str, refusal: str = "Code de rôle : majuscules, chiffres et _ (3 à 64 caractères), commençant par une lettre.") -> str:
    code = value.strip().upper()
    if not _CODE.match(code):
        raise RuleViolation(refusal, 422)
    return code


@dataclass(frozen=True, slots=True)
class Governor:
    """The person who acts on the team, with their own rights."""
    user_id: UUID
    permissions: Collection[str]

    def check_target(self, user_id: UUID, held: Collection[str]) -> None:
        if user_id == self.user_id:
            raise RuleViolation("Action impossible sur votre propre compte : utilisez « Sécurité et appareils », ou demandez à un autre Manager.", 403)
        if set(held) - set(self.permissions):
            raise RuleViolation("Ce compte détient des capacités que vous n’avez pas : action refusée.", 403)

    def check_delegation(self, catalog: Mapping[str, Mapping[str, Any]], wanted: Iterable[str]) -> list[str]:
        """Platform rights only, never a reserved one, never one this person does not hold."""
        rights = sorted(set(wanted))
        unknown = [x for x in rights if x not in catalog]
        if unknown:
            raise RuleViolation("Capacités inconnues ou non plateforme : " + ", ".join(unknown), 422)
        reserved = [x for x in rights if catalog[x]["reserved"]]
        if reserved:
            raise RuleViolation("Capacités réservées, non délégables dans un rôle personnalisé : " + ", ".join(reserved), 403)
        lacking = [x for x in rights if x not in self.permissions]
        if lacking:
            raise RuleViolation("Vous ne pouvez pas déléguer une capacité que vous ne détenez pas : " + ", ".join(lacking), 403)
        return rights

    def holds_all(self, capabilities: Iterable[str]) -> bool:
        return not set(capabilities) - set(self.permissions)


@dataclass(frozen=True, slots=True)
class TeamRole:
    id: Any
    code: str
    label: str
    description: str
    kind: str
    status: str
    version: int
    capabilities: tuple[str, ...]

    @property
    def standard(self) -> bool:
        return self.kind != "PLATFORM_CUSTOM"

    def check_change(self, version: int, reason: str | None) -> None:
        if self.standard:
            raise RuleViolation("Les rôles standard ne se modifient pas ici : ils relèvent d’une décision du propriétaire.", 403)
        if self.status == "ARCHIVED":
            raise RuleViolation("Rôle archivé : clonez-le pour en créer une nouvelle version.")
        if self.version != version:
            raise RuleViolation("Ce rôle a été modifié entre-temps ; rechargez-le.")
        if self.status == "ACTIVE" and len((reason or "").strip()) < 5:
            raise RuleViolation("Motif obligatoire (5 caractères minimum) : ce rôle actif est attribué.", 422)

    def check_status_change(self) -> None:
        if self.standard:
            raise RuleViolation("Le statut des rôles standard relève d’une décision du propriétaire.", 403)

    def check_activation(self) -> None:
        if self.status != "DRAFT":
            raise RuleViolation("Seul un brouillon peut être activé.")
        if not self.capabilities:
            raise RuleViolation("Un rôle sans capacité ne peut pas être activé.")

    def differences(self, capabilities: Iterable[str]) -> tuple[list[str], list[str]]:
        new = set(capabilities)
        return sorted(new - set(self.capabilities)), sorted(set(self.capabilities) - new)


@dataclass(frozen=True, slots=True)
class TeamFilter:
    """What the list of members shows: words of the name or e-mail, state, role."""
    words: tuple[str, ...] = ()
    status: str | None = None
    role: str | None = None

    @classmethod
    def of(cls, q: str | None, status: str | None, role: str | None) -> TeamFilter:
        if (status and status not in MEMBER_STATUS) or (role and not _CODE.match(role)) or (q and len(q) > 80):
            raise RuleViolation("Filtre inconnu", 422)
        return cls(words(q), status, role)


def words(q: str | None) -> tuple[str, ...]:
    return tuple(w for w in re.split(r"[\s\-'’.,;:/]+", (q or "").strip()) if w)[:5]


def candidate_words(q: str) -> tuple[str, ...]:
    if len((q or "").strip()) < 2 or len(q) > 80:
        raise RuleViolation("Saisissez au moins 2 caractères.", 422)
    return words(q)


def end_of_grant(until: datetime | None, now: datetime) -> datetime | None:
    if until is None:
        return None
    until = until if until.tzinfo else until.replace(tzinfo=timezone.utc)
    if until <= now:
        raise RuleViolation("La date de fin doit être dans le futur.", 422)
    return until


def check_a_manager_remains(others: int) -> None:
    if others == 0:
        raise RuleViolation("Impossible : ce compte est le dernier Manager système actif.")


def check_new_member(governor: Governor, user_id: UUID, *, active: bool, member: bool) -> None:
    if user_id == governor.user_id:
        raise RuleViolation("Action impossible sur votre propre compte.", 403)
    if not active:
        raise RuleViolation("Ce compte est désactivé : il ne peut pas recevoir d’accès plateforme.")
    if member:
        raise RuleViolation("Ce compte est déjà membre de l’équipe plateforme : modifiez ses rôles depuis sa fiche.")


def check_can_complete(*, has_role: bool, usable: bool) -> None:
    if not has_role:
        raise RuleViolation("Une capacité supplémentaire complète un rôle plateforme : attribuez d’abord un rôle actif.")
    if not usable:
        raise RuleViolation("Compte suspendu ou désactivé : réactivez-le d’abord.")


def check_invitation_can_be_resent(state: str | None, active: bool) -> None:
    if state not in ("PENDING", "EXPIRED") or not active:
        raise RuleViolation("Aucune invitation en attente pour ce compte.")


def check_password_link(state: str | None, *, active: bool, suspended: bool) -> None:
    """The link of a member who already entered once. Whoever never did needs his invitation again, not a new password."""
    if not active or suspended:
        raise RuleViolation("Compte suspendu ou désactivé : réactivez-le d’abord.")
    if state in ("PENDING", "EXPIRED"):
        raise RuleViolation("Cette personne n’a pas encore activé son compte : renvoyez-lui l’invitation.")


def rights_summary(catalog: Mapping[str, Mapping[str, Any]], roles: Mapping[str, Mapping[str, Any]], grants: list[dict[str, Any]]) -> dict[str, Any]:
    """Why does this account hold each right? Every origin is listed once per right (role or individual)."""
    origins: dict[str, list[dict[str, Any]]] = {}
    for code, role in sorted(roles.items(), key=lambda kv: kv[1]["label"].lower()):
        for cap in role["caps"]:
            origins.setdefault(cap, []).append({"kind": "ROLE", "code": code, "label": role["label"]})
    inherited = set(origins)
    if roles:
        for g in grants:
            origins.setdefault(g["capability_code"], []).append({"kind": "GRANT", "granted_by": g["granted_by"], "granted_at": g["created_at"],
                                                                 "valid_until": g["valid_until"], "reason": g["reason"]})
    items = [{"code": code, "label": catalog.get(code, {}).get("label", code), "group_name": catalog.get(code, {}).get("group_name", "Autres"),
              "risk": catalog.get(code, {}).get("risk"), "origins": src} for code, src in sorted(origins.items())]
    supplementary = {g["capability_code"] for g in grants} - inherited if roles else set()
    return {"capabilities": items, "inherited_count": len(inherited), "supplementary_count": len(supplementary), "effective_count": len(origins), "grants": grants,
            "non_delegable": [{"code": k, "label": v["label"], "group_name": v["group_name"], "reason": v["reserved_reason"]} for k, v in catalog.items() if v["reserved"]]}


SECOND_FACTOR_RESET = "Validation en deux étapes réinitialisée"


def second_factor_reset_letter(manager: str, *, password_reset: bool, reason: str) -> str:
    """The account is told at once: if the reset was not legitimate, its owner can react (decision 2026-10-13)."""
    return (f"{manager} a réinitialisé votre validation en deux étapes" + (" et votre mot de passe" if password_reset else "")
            + f". Motif : {reason.strip()}. Vous configurerez une nouvelle application à votre prochaine connexion. "
            "Si vous n’êtes pas à l’origine de cette demande, prévenez immédiatement un autre Manager système.")
