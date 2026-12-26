"""What the platform team screens show."""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from edusync.modules.platform_team.application.commands import expire_grants
from edusync.modules.platform_team.domain import team as rules
from edusync.modules.platform_team.domain.team import TEAM_CAP, TeamFilter
from edusync.modules.platform_team.ports.team import Journal, MemberBook, RoleBook, SecondFactor, TeamReader
from edusync.shared.application.context import ActorContext
from edusync.shared.application.errors import NotFound


@dataclass(slots=True)
class TeamQueries:
    reader: TeamReader
    roles: RoleBook
    members: MemberBook
    journal: Journal
    second_factor: SecondFactor

    def me(self, actor: ActorContext) -> dict[str, Any]:
        avatar = self.reader.avatar(actor.user_id)
        return {"user": dict(self.reader.identity(actor.user_id)), "roles": self.reader.my_roles(actor.user_id), "permissions": sorted(actor.permissions),
                "active_managers": self.members.active_managers() if TEAM_CAP in actor.permissions else None, "recommended_managers": rules.RECOMMENDED_MANAGERS,
                "avatar_version": avatar[:16] if avatar else None}

    def capabilities(self, actor: ActorContext) -> list[dict[str, Any]]:
        return [{**v, "held": k in actor.permissions, "delegable": not v["reserved"] and k in actor.permissions} for k, v in self.roles.catalog().items()]

    def page(self, actor: ActorContext, wanted: TeamFilter, after: tuple[str, UUID] | None, limit: int) -> dict[str, Any]:
        limit = max(1, min(limit, 100))
        expire_grants(self.members, self.journal)
        total, rows = self.reader.count(wanted), self.reader.page(wanted, after, limit + 1)
        more, rows = len(rows) > limit, rows[:limit]
        return {"items": [{**r, "is_me": r["id"] == actor.user_id} for r in rows], "total": total, "has_more": more, "limit": limit,
                "active_managers": self.members.active_managers()}

    def candidates(self, words: Sequence[str]) -> list[dict[str, Any]]:
        """Accounts of EduSync that are not platform members: the same identity receives the access, never a duplicate."""
        return self.reader.candidates(words)

    def member(self, actor: ActorContext, user_id: UUID) -> dict[str, Any]:
        user = self.reader.member(user_id)
        if user is None:
            raise NotFound("Compte introuvable")
        roles = self.reader.roles_of(user_id)
        if not roles:
            raise NotFound(rules.NOT_A_MEMBER)
        expire_grants(self.members, self.journal)
        rights = rules.rights_summary(self.roles.catalog(), self.reader.role_rights(self.members.active_role_codes(user_id)), self.reader.grants_of(user_id))
        changed, factor = self.reader.last_rights_change(user_id), self.second_factor.status(user_id)
        return {**user, **self.reader.activity(user_id), "roles": roles, "effective_permissions": sorted(self.members.permissions_of(user_id)),
                "sessions": self.reader.sessions(user_id), "audit": self.reader.history(user_id), "is_me": user_id == actor.user_id,
                "is_member": any(r["active"] for r in roles), **rights, "rights_changed": dict(changed) if changed else None,
                # the state of the second factor only: never the secret nor the codes
                "mfa": {k: factor[k] for k in ("enrolled", "confirmed_at", "recovery_codes_remaining")}}
