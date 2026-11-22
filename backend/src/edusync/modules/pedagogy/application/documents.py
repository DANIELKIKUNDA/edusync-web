"""School identity for the pedagogy documents. The printable sheet itself is the parent's validated « FICHE DES POINTS »
(application/points_sheet.py, lot 4) — it replaced the lot 3c sheet."""
from __future__ import annotations

from typing import Any

from sqlalchemy import text


def school_identity(conn, school_id) -> dict[str, Any]:
    from edusync.adapters.postgres_repositories import PostgresSchoolRepository
    from edusync.modules.documents.application.identity import apply_document_preferences
    school = PostgresSchoolRepository(conn).get(school_id)
    if not school:
        return {"name": "École"}
    logo = conn.execute(text("SELECT logo_object_key FROM school_branding WHERE school_id=:s"), {"s": str(school_id)}).scalar_one_or_none()
    return apply_document_preferences(conn, {"id": str(school_id), "name": school.name, "logo_object_key": logo, "email": school.email,
                                              "phone": school.phone, "address": school.address, "city": school.city, "province": school.province})
