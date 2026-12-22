"""The school's logo for the pedagogy documents (architecture of 20/12/2026: SQL only in adapters)."""
from __future__ import annotations

from sqlalchemy import text


class PostgresPedagogyDocumentsDesk:
    def __init__(self, connection):
        self.connection = connection

    def logo_key(self, params):
        return self.connection.execute(text("SELECT logo_object_key FROM school_branding WHERE school_id=:s"), params).scalar_one_or_none()
