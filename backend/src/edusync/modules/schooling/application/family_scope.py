from __future__ import annotations

from typing import Iterable
from uuid import UUID


def require_whole_family_scope(repo, school_id: UUID, family_id: UUID, scopes: Iterable[tuple[str, str | None]]) -> None:
    """Shared-family mutations must not affect children in another section.

    A section director may read the scoped children of a shared household, but changing its common identity or guardians
    requires SCHOOL scope."""
    if any(kind == "SCHOOL" for kind, _ in scopes):
        return
    visible = repo._visible_ids(school_id, scopes)
    if visible is not None and not repo.children_of(school_id, family_id).issubset(visible):
        raise PermissionError("Foyer partagé avec une autre section : modification réservée au périmètre école")
