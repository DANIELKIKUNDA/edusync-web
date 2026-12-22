"""SQL of platform_router.py, moved out of the route (architecture of 20/12/2026)."""
from __future__ import annotations

from sqlalchemy import text



class PostgresSchoolModulesPlatformDesk:
    def __init__(self, connection):
        self.connection = connection

    def select_schools(self, params):
        return self.connection.execute(text("SELECT id,code,name,status FROM schools WHERE id=:s"), params).mappings().first()
