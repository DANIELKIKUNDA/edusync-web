"""Write side of « Qui voit quoi dans mon école »: the school changes its policy (audited)."""
from __future__ import annotations

from uuid import uuid4

from edusync.adapters.postgres_repositories import PostgresAuditRepository
from edusync.adapters.postgres_visibility import PostgresVisibilityDesk
from edusync.adapters.postgres_visibility_read_model import PostgresVisibilityReadModel
from edusync.modules.audit.domain.audit import AuditRecord
from edusync.modules.visibility.domain import policy as vp
from edusync.shared.application.context import ActorContext
from edusync.shared.application.errors import Refused


def wanted_levels(template: str | None, levels: dict[str, int] | None) -> dict[str, int]:
    """A model and/or one level per public, each within what that public may see."""
    wanted = dict(vp.TEMPLATES[template]) if template in vp.TEMPLATES else {}
    if template and not wanted:
        raise Refused("Modèle inconnu.", 422)
    wanted.update(levels or {})
    if not wanted:
        raise Refused("Choisissez un modèle ou un niveau.", 422)
    for audience, level in wanted.items():
        if audience not in vp.AUDIENCES or not isinstance(level, int) or not 0 <= level <= vp.MAX_LEVEL[audience]:
            raise Refused(f"Niveau impossible pour {vp.LABELS.get(audience, audience)}.", 422)
    return wanted


def change_policy(conn, actor: ActorContext, wanted: dict[str, int], *, template: str | None) -> None:
    before = PostgresVisibilityReadModel(conn).chosen_levels(actor.school_id)
    for audience, level in wanted.items():
        PostgresVisibilityDesk(conn).insert_school_visibility_policies({"s": str(actor.school_id), "a": audience, "l": level,
                                                                       "u": str(actor.user_id)})
    PostgresAuditRepository(conn).append(AuditRecord(action="SCHOOL_VISIBILITY_POLICY_CHANGED", entity_type="SchoolVisibilityPolicy",
        entity_id=actor.school_id, actor_user_id=actor.user_id, school_id=actor.school_id, source=actor.source, reason=template,
        old_data=before, new_data=wanted, correlation_id=uuid4()))
