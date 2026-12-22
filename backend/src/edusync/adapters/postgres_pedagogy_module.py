"""SQL of pedagogy_router.py, moved out of the route (architecture of 20/12/2026)."""
from __future__ import annotations

from sqlalchemy import text



class PostgresPedagogyModuleDesk:
    def __init__(self, connection):
        self.connection = connection

    def latest_referential_version(self):
        return self.connection.execute(text("SELECT code FROM ref_programme_versions ORDER BY loaded_at DESC LIMIT 1")).scalar()
