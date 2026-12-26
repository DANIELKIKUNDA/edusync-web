"""Write side of « Qui voit quoi dans mon école »: the school changes its policy (audited)."""
from __future__ import annotations

from dataclasses import dataclass
from uuid import uuid4

from edusync.modules.audit.domain.audit import AuditRecord
from edusync.modules.audit.ports.repositories import AuditRepository
from edusync.modules.visibility.ports.visibility import PolicyStore
from edusync.shared.application.context import ActorContext


@dataclass(slots=True)
class ChangePolicyHandler:
    store: PolicyStore
    audit: AuditRepository
    actor: ActorContext

    def change(self, wanted: dict[str, int], *, template: str | None) -> None:
        a = self.actor
        before = self.store.chosen_levels(a.school_id)
        for audience, level in wanted.items():
            self.store.set_level(a.school_id, audience, level, a.user_id)
        self.audit.append(AuditRecord(action="SCHOOL_VISIBILITY_POLICY_CHANGED", entity_type="SchoolVisibilityPolicy", entity_id=a.school_id,
                                      actor_user_id=a.user_id, school_id=a.school_id, source=a.source, reason=template, old_data=before, new_data=wanted,
                                      correlation_id=uuid4()))
