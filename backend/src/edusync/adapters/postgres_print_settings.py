"""The print settings of the school in PostgreSQL."""
from __future__ import annotations

from dataclasses import asdict, fields
from uuid import UUID

from sqlalchemy import text

from edusync.modules.finance_checkout.domain.print_settings import PrintSettings

_NAMES = [f.name for f in fields(PrintSettings)]
_COLUMNS = ",".join(_NAMES)


class PostgresPrintSettings:
    def __init__(self, conn, school_id: UUID, user_id: UUID | None = None):
        self.conn, self.school_id, self.user_id = conn, school_id, user_id

    def read(self) -> dict:
        """The stored settings with their version, or the usual ones (version 0) when the school never set them."""
        row = self.conn.execute(text(f"SELECT {_COLUMNS},version FROM school_print_settings WHERE school_id=:sid"), {"sid": str(self.school_id)}).mappings().first()
        return dict(row) if row else {**asdict(PrintSettings()), "version": 0}

    def current(self):
        stored = self.read()
        return PrintSettings(**{n: stored[n] for n in _NAMES})

    def save(self, settings):
        row = self.conn.execute(text(f"""INSERT INTO school_print_settings(school_id,{_COLUMNS},updated_by) VALUES(:sid,{','.join(':' + n for n in _NAMES)},:uid)
              ON CONFLICT(school_id) DO UPDATE SET {','.join(f'{n}=EXCLUDED.{n}' for n in _NAMES)},updated_by=EXCLUDED.updated_by,updated_at=now(),version=school_print_settings.version+1
              RETURNING {_COLUMNS},version"""), {**asdict(settings), "sid": str(self.school_id), "uid": str(self.user_id)}).mappings().one()
        return dict(row)
