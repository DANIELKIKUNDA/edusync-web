"""The palmarès of several schools, reading side: each school on its own connection, under its own row-level rules."""
from __future__ import annotations

import logging
from concurrent.futures import ThreadPoolExecutor

from edusync.adapters.organisation_figures_read_model import AT_ONCE
from edusync.adapters.pedagogy_honours_read_model import PostgresHonoursReader
from edusync.adapters.postgres_effectifs import PostgresEffectifsRepository

log = logging.getLogger(__name__)


class PostgresSchoolPalmares:
    def __init__(self, tenant_db):
        self.tenant_db = tenant_db

    def each(self, schools, read, unreadable):
        if not schools:
            return []
        with ThreadPoolExecutor(max_workers=min(AT_ONCE, len(schools))) as together:
            return list(together.map(lambda s: self._one(s, read, unreadable), schools))

    def _one(self, school, read, unreadable):
        try:
            with self.tenant_db.tenant_transaction(school_id=school["id"]) as conn:
                return read(school, PostgresHonoursReader(conn, school["id"]), PostgresEffectifsRepository(conn).year(school["id"]))
        except Exception:  # noqa: BLE001 — one school in trouble is said so; the others are still shown
            log.exception("organisation results: a school could not be read", extra={"school_id": str(school["id"])})
            return unreadable(school)
