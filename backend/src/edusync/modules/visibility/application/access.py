"""What the school's choice « Qui voit quoi » leaves to a person: his money rights, and the classes whose payments he follows."""
from __future__ import annotations

from edusync.adapters.postgres_visibility_read_model import PostgresVisibilityReadModel
from edusync.modules.school_modules.application.service import finance_active, rights_without_finance
from edusync.modules.visibility.domain import policy as vp


def narrow(conn, school_id, user_id, permissions, scopes=None, active_role=None):
    """The money capabilities that come only from a public the school set below 4 are taken away (with their scopes).
    A school without the finance module (owner, 2026-12-23) keeps none of them, whatever the role or the exception."""
    if not finance_active(conn, school_id):
        return rights_without_finance(conn, school_id, user_id, permissions, scopes, active_role)
    unchanged = (permissions, scopes) if scopes is not None else permissions
    reads = PostgresVisibilityReadModel(conn)
    restricted = vp.restricted_roles(reads.chosen_levels(school_id))
    if not restricted or not any(vp.is_money(c) for c in permissions) or not reads.holds_one_of(school_id, user_id, restricted):
        return unchanged
    return vp.keep_rights(permissions, scopes, reads.money_from_other_roles(school_id, user_id, restricted), reads.aliases())


def standing_classes(conn, school_id, user_id, membership_id) -> dict[str, int]:
    """Every class whose payments the person may follow, with the level the school opened to him for it."""
    if not finance_active(conn, school_id):
        return {}
    reads = PostgresVisibilityReadModel(conn)
    levels = vp.all_levels(reads.chosen_levels(school_id))
    classes = [(vp.ROLE_AUDIENCE[role], ids) for role, ids in reads.classes_by_role(school_id, user_id, list(vp.ROLE_AUDIENCE))]
    if levels["TITULAIRE"] > 0:
        classes.append(("TITULAIRE", reads.titular_classes(school_id, membership_id)))
    if levels["ENSEIGNANT"] > 0:
        classes.append(("ENSEIGNANT", reads.taught_classes(school_id, membership_id)))
    return vp.standing_levels(levels, classes)
