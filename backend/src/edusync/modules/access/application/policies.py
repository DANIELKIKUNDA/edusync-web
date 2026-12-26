"""Adjusting a standard role for one school, under the separation of duties (rules: domain/role_policies.py)."""
from __future__ import annotations

from collections.abc import Collection, Mapping
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from edusync.modules.access.domain import role_policies as rules
from edusync.modules.access.ports.role_policies import RolePolicyBook


@dataclass(slots=True)
class RolePolicies:
    book: RolePolicyBook
    school_id: UUID

    def role_effective(self, role_id: UUID) -> set[str]:
        return rules.effective(self.book.baseline(role_id), self.active_policies(role_id), self.book.catalog())

    def active_policies(self, role_id: UUID) -> list[dict[str, Any]]:
        return self.book.active(self.school_id, role_id)

    def member_effective(self, membership_id: UUID | str) -> set[str]:
        return self.book.held_by(self.school_id, membership_id)

    def holders(self, role_id: UUID) -> list[str]:
        return self.book.holders(self.school_id, role_id)

    def rules(self) -> list[dict[str, Any]]:
        return [rules.with_effect(r) for r in self.book.rules(self.school_id)]

    def evaluate(self, *, added: Collection[str], affected_members: list[str], self_hit: str | None, kind: str, approving: bool = False) -> dict[str, Any]:
        return rules.judge(self.rules(), added=added, held_before=(self.member_effective(m) for m in affected_members), concerned=len(affected_members),
                           self_hit=self_hit, kind=kind, approving=approving)

    def plan(self, role: Mapping[str, Any], desired: Collection[str]) -> dict[str, Any]:
        return rules.plan(role, desired=desired, baseline=self.book.baseline(role["id"]), locked=self.book.locked(role["id"]), current=self.active_policies(role["id"]),
                          cat=self.book.catalog())

    def apply(self, role_id: UUID, plan: Mapping[str, Any], *, reason: str, user_id: UUID, request_id: UUID | None = None) -> None:
        for p in plan["withdraw"]:
            self.book.withdraw(p["id"], user_id, reason)
        for code, effect in plan["create"]:
            self.book.add(self.school_id, role_id, code, effect, reason=reason, user_id=user_id, request_id=request_id)

    def assert_managers_remain(self) -> None:
        """The school always keeps at least one active member holding the access manager capability (policies included)."""
        rules.check_managers(self.book.holders_of(self.school_id, rules.MANAGER_CAPABILITY))
