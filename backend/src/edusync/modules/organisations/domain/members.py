"""The two roles of an organisation (owner: « pour ne pas aller trop loin »). They only read: neither gives a right in a school."""
from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from uuid import UUID

from edusync.modules.organisations.domain.policy import ENTER_SCHOOL, FAMILIES, PUPIL_NAMES, SUBJECTS, Policy
from edusync.shared.domain.errors import RuleViolation

RESPONSIBLE, OBSERVER = "RESPONSIBLE", "OBSERVER"
ROLES = {RESPONSIBLE: "Responsable de l’organisation", OBSERVER: "Observateur"}
_FIGURES_ONLY = frozenset({PUPIL_NAMES, FAMILIES, ENTER_SCHOOL})           # never for an observer


def check_role(role: str) -> str:
    if role not in ROLES:
        raise RuleViolation("Choisissez le rôle : responsable ou observateur.", 422)
    return role


@dataclass(frozen=True, slots=True)
class OrganisationActor:
    """Who is reading, for which organisation, and what the policy lets this role see. Built again at every request."""
    user_id: UUID
    organisation_id: UUID
    organisation_code: str
    organisation_name: str
    role: str
    policy: Policy

    @property
    def sees(self) -> frozenset[str]:
        return self._for_role(self.policy.visible)

    def sees_at(self, modules: Iterable[str]) -> frozenset[str]:
        return self._for_role(self.policy.visible_at(modules))

    def _for_role(self, subjects: frozenset[str]) -> frozenset[str]:
        return subjects - _FIGURES_ONLY if self.role == OBSERVER else subjects

    def require(self, subject: str) -> None:
        if subject not in self.sees:
            raise RuleViolation(f"Votre organisation ne voit pas ceci : {SUBJECTS[subject].lower()}.", 403)

    def require_at(self, subject: str, modules: Iterable[str]) -> None:
        """In one school: the school may not have the module that holds it."""
        self.require(subject)
        if subject not in self.sees_at(modules):
            raise RuleViolation(f"Cette école n’utilise pas la partie d’EduSync qui montre ceci : {SUBJECTS[subject].lower()}.", 403)
