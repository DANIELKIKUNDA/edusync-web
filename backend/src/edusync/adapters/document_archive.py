"""The archive of documents, plugged on the object storage the application was started with, and the school's logo.

Tenant isolation is layered: object keys are built server-side under schools/<school_id>/, PostgreSQL metadata is under FORCE RLS,
every read re-checks that the key belongs to the caller's school, and the bucket is private."""
from __future__ import annotations

import logging
from io import BytesIO
from typing import Any
from uuid import UUID

from edusync.adapters.postgres_documents import record_generation, record_official_pdf
from edusync.modules.documents.application.archive import DocumentArchive, Generated, discard, read_official
from edusync.modules.documents.domain.files import check_logo_size, logo_format, own_logo_key
from edusync.shared.application.object_storage import ObjectStorageError, ObjectStoragePort

log = logging.getLogger("edusync.documents")
_storage: ObjectStoragePort | None = None


def configure_storage(storage: ObjectStoragePort | None) -> None:
    """Called once by the application factory; document generators read the logo through it."""
    global _storage
    _storage = storage


def storage_available() -> bool:
    return _storage is not None


class PostgresGenerationLog:
    def __init__(self, conn):
        self.conn = conn

    def record(self, facts) -> None:
        with self.conn.begin_nested():          # savepoint: a failure never aborts the business transaction that produced the document
            record_generation(self.conn, dict(facts))

    def record_official(self, facts) -> None:
        record_official_pdf(self.conn, dict(facts))


def _archive(conn, actor) -> DocumentArchive:
    return DocumentArchive(_storage, PostgresGenerationLog(conn), actor.school_id, actor.user_id)


def archive_generated(conn, actor, **document: Any) -> str | None:
    return _archive(conn, actor).keep(Generated(**document)) if _storage is not None else None


def archive_generated_tx(services, actor, **document: Any) -> str | None:
    """Same as archive_generated, for routes that build the document after their read transaction."""
    if _storage is None:
        return None
    try:
        with services.tenant_db.tenant_transaction(school_id=actor.school_id, user_id=actor.user_id) as conn:
            return archive_generated(conn, actor, **document)
    except Exception:  # noqa: BLE001 — archiving never blocks the download
        log.exception("document archive transaction failed")
        return None


def archive_official_pdf_strict(conn, actor, **document: Any) -> tuple[str, str]:
    if _storage is None:
        raise ObjectStorageError("Archivage officiel indisponible")
    return _archive(conn, actor).keep_official(Generated(fmt="PDF", **document))


def read_official_pdf(key: str, school_id: UUID | str) -> bytes:
    return read_official(_storage, key, school_id)


def discard_official_pdf(key: str) -> None:
    discard(_storage, key)


def validate_logo(data: bytes) -> tuple[str, str]:
    kind = logo_format(data)
    from PIL import Image
    try:
        with Image.open(BytesIO(data)) as img:
            img.verify()
        with Image.open(BytesIO(data)) as img:
            size = img.size
    except Exception as exc:  # noqa: BLE001 — any decoding error means a corrupt or disguised file
        raise ValueError("Image illisible ou corrompue.") from exc
    check_logo_size(*size)
    return kind


def logo_stream(school: dict[str, Any]) -> BytesIO | None:
    """Logo for PDF/XLSX generators. Never reads a server file path; only this school's stored object."""
    key = own_logo_key(school)
    if key is None or _storage is None:
        return None
    try:
        return BytesIO(_storage.get(key))
    except (ObjectStorageError, ValueError):
        log.warning("school logo unavailable for documents", extra={"school_id": str(school.get("id"))})
        return None
