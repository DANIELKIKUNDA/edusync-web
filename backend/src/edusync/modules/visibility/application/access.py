"""What the school's choice « Qui voit quoi » leaves to a person: his money rights, and the classes whose payments he follows."""
from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from edusync.modules.school_modules.domain.catalog import ENROLLER_RIGHTS, ENROLLER_ROLE, with_enroller, without_finance
from edusync.modules.school_modules.ports.modules import FinanceSwitch
from edusync.modules.visibility.domain import policy as vp
from edusync.modules.visibility.ports.visibility import VisibilityReader


@dataclass(slots=True)
class PersonalAccess:
    modules: FinanceSwitch
    reads: VisibilityReader

    def narrow(self, school_id: UUID, user_id: UUID, permissions, scopes=None, active_role: str | None = None):
        """The money capabilities that come only from a public the school set below 4 are taken away (with their scopes).
        A school without the finance module (owner, 2026-12-23) keeps none of them, whatever the role or the exception."""
        if not self.modules.finance_active(school_id):
            return self._without_finance(school_id, user_id, permissions, scopes, active_role)
        unchanged = (permissions, scopes) if scopes is not None else permissions
        restricted = vp.restricted_roles(self.reads.chosen_levels(school_id))
        if not restricted or not any(vp.is_money(c) for c in permissions) or not self.reads.holds_one_of(school_id, user_id, restricted):
            return unchanged
        return vp.keep_rights(permissions, scopes, self.reads.money_from_other_roles(school_id, user_id, restricted), self.reads.aliases())

    def _without_finance(self, school_id: UUID, user_id: UUID, permissions, scopes, active_role: str | None):
        """No money right, and the secretariat enrolls."""
        kept = without_finance(permissions, scopes)
        rights, kept_scopes = kept if scopes is not None else (kept, None)
        granted = self.modules.enroller_grants(school_id, user_id, role=ENROLLER_ROLE, rights=ENROLLER_RIGHTS, active_role=active_role)
        return with_enroller(rights, kept_scopes, granted) if granted else kept

    def standing_classes(self, school_id: UUID, user_id: UUID, membership_id: UUID) -> dict[str, int]:
        """Every class whose payments the person may follow, with the level the school opened to him for it."""
        if not self.modules.finance_active(school_id):
            return {}
        levels = vp.all_levels(self.reads.chosen_levels(school_id))
        classes = [(vp.ROLE_AUDIENCE[role], ids) for role, ids in self.reads.classes_by_role(school_id, user_id, list(vp.ROLE_AUDIENCE))]
        if levels["TITULAIRE"] > 0:
            classes.append(("TITULAIRE", self.reads.titular_classes(school_id, membership_id)))
        if levels["ENSEIGNANT"] > 0:
            classes.append(("ENSEIGNANT", self.reads.taught_classes(school_id, membership_id)))
        return vp.standing_levels(levels, classes)
