"""What the screens read about organisations: the platform's register, the space of the organisation, the school itself."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any
from uuid import UUID

from edusync.modules.organisations.domain.members import ROLES, OrganisationActor
from edusync.modules.organisations.domain.organisation import KINDS
from edusync.modules.organisations.domain.policy import Policy
from edusync.modules.organisations.ports.reading import Access, OrganisationDirectory, OwnOrganisation, Portfolio, Row
from edusync.modules.organisations.ports.registry import SchoolModules
from edusync.shared.application.errors import NotFound


def _policy(policy: Policy) -> dict[str, Any]:
    return {"subjects": policy.explained(), "dropout_alert": policy.dropout_alert, "payment_alert": policy.payment_alert, "version": policy.version}


@dataclass(slots=True)
class RegisterQueries:
    directory: OrganisationDirectory

    def search(self, q: str | None = None, kind: str | None = None, status: str | None = None) -> list[dict[str, Any]]:
        return [{**r, "kind_label": KINDS[r["kind"]]} for r in self.directory.search((q or "").strip() or None, kind, status)]

    def sheet(self, organisation_id: UUID) -> dict[str, Any]:
        found = self.directory.sheet(organisation_id)
        if found is None:
            raise NotFound("Organisation introuvable")
        return {**found, "kind_label": KINDS[found["kind"]], "policy": _policy(self.directory.policy(organisation_id)),
                "schools": [dict(s) for s in self.directory.schools(organisation_id)],
                "members": [{**m, "role_label": ROLES[m["role"]]} for m in self.directory.members(organisation_id)],
                "history": [dict(h) for h in self.directory.history(organisation_id)]}

    def free_schools(self, q: str | None) -> list[Row]:
        """The schools that belong to no organisation, to attach one."""
        return self.directory.free_schools((q or "").strip() or None, 30)


@dataclass(slots=True)
class AccessQueries:
    """Asked at the sign-in, at a change of space and at every request."""
    access: Access

    def spaces(self, user_id: UUID) -> list[dict[str, Any]]:
        return [{"id": r["id"], "code": r["code"], "name": r["name"], "role_label": ROLES[r["role"]]} for r in self.access.of_person(user_id)]

    def by_code(self, user_id: UUID, code: str | None) -> OrganisationActor | None:
        wanted = (code or "").strip().upper()
        found = next((r["id"] for r in self.access.of_person(user_id) if r["code"] == wanted), None)
        return self.actor(found, user_id) if found else None

    def actor(self, organisation_id: UUID, user_id: UUID) -> OrganisationActor | None:
        row = self.access.member(organisation_id, user_id)
        return OrganisationActor(user_id, organisation_id, row["code"], row["name"], row["role"], self.access.policy(organisation_id)) if row else None


@dataclass(slots=True)
class SpaceQueries:
    """The space of an organisation, always limited to its own schools."""
    portfolio: Portfolio
    actor: OrganisationActor

    def me(self) -> dict[str, Any]:
        a = self.actor
        return {"organisation": {"id": str(a.organisation_id), "name": a.organisation_name, "kind_label": KINDS[a.policy.kind]}, "role": a.role,
                "role_label": ROLES[a.role], "sees": sorted(a.sees), "policy": _policy(a.policy)}

    def schools(self, q: str | None = None) -> list[dict[str, Any]]:
        return [self._line(s) for s in self.portfolio.schools(self.actor.organisation_id, (q or "").strip() or None)]

    def school(self, school_id: UUID) -> dict[str, Any]:
        found = self.portfolio.school(self.actor.organisation_id, school_id)
        if found is None:
            raise NotFound("École introuvable dans votre organisation")
        return self._line(found)

    def _line(self, school: Row) -> dict[str, Any]:
        return {k: school[k] for k in ("id", "code", "name", "city", "province", "status", "attached_at")} | {"sees": sorted(self.actor.sees_at(school["modules"]))}


@dataclass(slots=True)
class OwnOrganisationQueries:
    """« Votre organisation »: what the school reads about who follows it."""
    own: OwnOrganisation
    modules: SchoolModules

    def view(self, school_id: UUID) -> dict[str, Any]:
        found = self.own.of_school(school_id)
        if found is None:
            return {"attached": False}
        row, policy = found
        return {"attached": True, "name": row["name"], "kind_label": KINDS[row["kind"]], "since": row["attached_at"], "suspended": row["status"] != "ACTIVE",
                "subjects": policy.explained(self.modules.active_codes(school_id))}
