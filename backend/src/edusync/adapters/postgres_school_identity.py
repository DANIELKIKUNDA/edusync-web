"""Name, contacts and logo key of the school, with its document preferences (motto, signatory, logo choice)."""
from __future__ import annotations

from typing import Any

from edusync.adapters.postgres_documents import document_preferences_row, school_identity_row
from edusync.adapters.postgres_pedagogy_documents import PostgresPedagogyDocumentsDesk
from edusync.adapters.postgres_repositories import PostgresSchoolRepository
from edusync.modules.documents.domain.identity import with_preferences


def apply_document_preferences(conn, school: dict[str, Any]) -> dict[str, Any]:
    return with_preferences(school, document_preferences_row(conn, school["id"])) if school.get("id") else school


def load_school_identity(conn, school_id) -> dict[str, Any]:
    row = school_identity_row(conn, school_id)
    return apply_document_preferences(conn, {**dict(row), "id": str(row["id"])}) if row else {"name": "École"}


def pedagogy_school_identity(conn, school_id) -> dict[str, Any]:
    school = PostgresSchoolRepository(conn).get(school_id)
    if not school:
        return {"name": "École"}
    logo = PostgresPedagogyDocumentsDesk(conn).logo_key({"s": str(school_id)})
    return apply_document_preferences(conn, {"id": str(school_id), "name": school.name, "logo_object_key": logo, "email": school.email,
                                             "phone": school.phone, "address": school.address, "city": school.city, "province": school.province})
