"""Attaching a school, and what its direction is told. The school keeps its modules, its roles and its data."""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any
from uuid import UUID

from edusync.modules.organisations.domain.organisation import Organisation
from edusync.modules.organisations.domain.policy import OPEN, Policy
from edusync.shared.domain.errors import RuleViolation

# Who is told in the school, and may read « Votre organisation ».
DIRECTION_ROLES = ("ADMIN_SYSTEME_ECOLE", "PREFET_ETUDES", "PROMOTEUR", "GESTIONNAIRE")


def check_attach(organisation: Organisation, school: Mapping[str, Any], current: UUID | None) -> None:
    if not organisation.open:
        raise RuleViolation("Cette organisation est suspendue : remettez-la d’abord en service.")
    if school["status"] == "DISABLED":
        raise RuleViolation("Cette école est désactivée.")
    if current == organisation.id:
        raise RuleViolation("Cette école fait déjà partie de cette organisation.")
    if current is not None:
        raise RuleViolation("Cette école fait déjà partie d’une autre organisation : détachez-la d’abord.")


def attached_news(organisation: Organisation, policy: Policy, modules) -> tuple[str, str]:
    seen = ", ".join(line["label"].lower() for line in policy.explained(modules) if line["state"] == OPEN)
    return ("Votre école est rattachée à une organisation",
            f"Organisation : {organisation.name}. Elle peut voir : {seen}. Elle ne modifie rien dans votre école, qui garde sa gestion.")


def detached_news(organisation: Organisation) -> tuple[str, str]:
    return ("Votre école ne fait plus partie d’une organisation",
            f"L’organisation {organisation.name} ne voit plus votre école. Toutes vos données restent chez vous.")


def policy_news(organisation: Organisation, policy: Policy, modules) -> tuple[str, str]:
    return ("Ce que votre organisation voit a changé", attached_news(organisation, policy, modules)[1])
