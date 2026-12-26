"""Keep the documents a school generated: a copy of the ordinary ones when possible, always of the numbered reports."""
from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from typing import Any
from uuid import UUID, uuid4

from edusync.modules.documents.domain.files import FORMATS, document_keys, is_document_of, safe_file_name
from edusync.modules.documents.ports.archive import GenerationLog
from edusync.shared.application.object_storage import ObjectStorageError, ObjectStoragePort

log = logging.getLogger("edusync.documents")


@dataclass(frozen=True, slots=True)
class Generated:
    data: bytes
    fmt: str
    document_code: str
    title: str
    file_name: str
    required_capability: str
    academic_year_id: UUID | str | None = None
    filters: dict[str, Any] | None = None


@dataclass(slots=True)
class DocumentArchive:
    storage: ObjectStoragePort
    generations: GenerationLog
    school_id: UUID | str
    user_id: UUID | str

    def keep(self, d: Generated) -> str | None:
        """Best effort: the user always receives the document; archiving failure is logged, never blocking."""
        if d.fmt not in FORMATS:
            return None
        try:
            facts = self._store(d)
        except (ObjectStorageError, ValueError):
            log.warning("document archive skipped: storage unavailable", extra={"document_code": d.document_code})
            return None
        try:
            self.generations.record({**facts, "y": str(d.academic_year_id) if d.academic_year_id else None, "fmt": d.fmt,
                                     "filters": json.dumps(d.filters or {}, default=str)})
        except Exception:  # noqa: BLE001
            log.exception("document archive metadata not recorded", extra={"document_code": d.document_code})
            return None
        return facts["id"]

    def keep_official(self, d: Generated) -> tuple[str, str]:
        """Store and index an official PDF or raise; callers roll back its numbered report on any failure.

        The object key is returned so a failed outer commit can remove its orphan object."""
        facts = self._store(d)
        try:
            self.generations.record_official(facts)
        except Exception:
            discard(self.storage, facts["key"])
            raise
        return facts["id"], facts["key"]

    def _store(self, d: Generated) -> dict[str, Any]:
        generation_id, name = uuid4(), safe_file_name(d.file_name)
        logical, key = document_keys(self.school_id, d.document_code, name, generation_id)
        stored = self.storage.put(key, d.data, content_type=FORMATS[d.fmt],
                                  metadata={"school-id": str(self.school_id), "generation-id": str(generation_id), "document-code": d.document_code})
        return {"id": str(generation_id), "sid": str(self.school_id), "code": d.document_code, "title": d.title[:240], "key": key, "logical": logical,
                "sha": stored.sha256, "size": stored.byte_size, "uid": str(self.user_id), "ct": FORMATS[d.fmt], "fn": name, "cap": d.required_capability}


def read_official(storage: ObjectStoragePort | None, key: str, school_id: UUID | str) -> bytes:
    if storage is None or not is_document_of(key, school_id):
        raise ObjectStorageError("Rapport officiel archivé indisponible")
    return storage.get(key)


def discard(storage: ObjectStoragePort | None, key: str) -> None:
    if storage is not None:
        try:
            storage.delete(key)
        except Exception:
            log.exception("official PDF orphan cleanup failed")
