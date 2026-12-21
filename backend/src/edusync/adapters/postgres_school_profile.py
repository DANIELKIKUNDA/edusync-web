"""School settings outside the academic structure: what the school prints (motto, the State's code, commune, province),
the signatory of its documents, the snapshots an audit keeps before a change, and the export / diagnostic reads.

The settings routes and the maintenance service ask; only this adapter speaks SQL (architecture of 20/12/2026)."""
from __future__ import annotations

from typing import Any
from uuid import UUID

from sqlalchemy import text

BULLETIN_IDENTITY = ('mineduc_code', 'commune', 'educational_province')


class PostgresSchoolProfile:
    def __init__(self, connection):
        self.connection = connection

    def _one(self, sql: str, **params):
        return self.connection.execute(text(sql), params)

    # --- identity printed on documents -------------------------------------------------------------------------------
    def motto(self, school_id: UUID) -> str | None:
        return self._one('SELECT motto FROM schools WHERE id=:sid', sid=str(school_id)).scalar_one_or_none()

    def save_motto(self, school_id: UUID, motto: str | None) -> None:
        self._one('UPDATE schools SET motto=:m WHERE id=:sid', m=motto, sid=str(school_id))

    def bulletin_identity(self, school_id: UUID) -> dict:
        row = self._one('SELECT mineduc_code,commune,educational_province FROM schools WHERE id=:sid', sid=str(school_id)).mappings().first()
        return {k: (row[k] if row else None) for k in BULLETIN_IDENTITY}

    def save_bulletin_identity(self, school_id: UUID, official: dict) -> None:
        self._one('UPDATE schools SET mineduc_code=:mineduc_code,commune=:commune,educational_province=:educational_province WHERE id=:sid',
                  **official, sid=str(school_id))

    # --- structure snapshots kept by the audit -----------------------------------------------------------------------
    def option_snapshot(self, school_id: UUID, code: str):
        return self._one("SELECT section_id,code,label,tariff_group_code,enabled,version FROM school_options WHERE school_id=:s AND code=:c",
                         s=school_id, c=code).first()

    def section_code(self, school_id: UUID, section_id) -> str | None:
        return self._one("SELECT code FROM school_sections WHERE school_id=:s AND id=:id", s=school_id, id=section_id).scalar()

    def class_snapshot(self, school_id: UUID, class_id: UUID):
        return self._one("SELECT code,label,status,enabled,version FROM school_classes WHERE school_id=:s AND id=:id", s=school_id, id=class_id).first()

    def class_option_snapshot(self, school_id: UUID, class_id: UUID):
        return self._one("SELECT option_id,version FROM school_classes WHERE school_id=:s AND id=:id", s=school_id, id=class_id).first()

    def visible_class_ids(self, school_id: UUID, scopes):
        from edusync.adapters.class_scope import visible_class_ids
        return visible_class_ids(self.connection.connection.driver_connection, school_id, scopes)

    # --- documents --------------------------------------------------------------------------------------------------
    def document_settings(self, school_id: UUID, *, with_version: bool = True):
        cols = 'signatory_name,signatory_title,show_school_logo' + (',version' if with_version else '')
        return self._one(f"SELECT {cols} FROM school_print_settings WHERE school_id=:sid", sid=str(school_id)).mappings().first()

    def save_document_settings(self, values: dict):
        return self._one("""INSERT INTO school_print_settings(school_id,signatory_name,signatory_title,show_school_logo,updated_by) VALUES(:sid,:n,:t,:l,:u)
            ON CONFLICT(school_id) DO UPDATE SET signatory_name=EXCLUDED.signatory_name,signatory_title=EXCLUDED.signatory_title,show_school_logo=EXCLUDED.show_school_logo,
            updated_by=EXCLUDED.updated_by,updated_at=now(),version=school_print_settings.version+1
            RETURNING signatory_name,signatory_title,show_school_logo,version""", **values).mappings().one()

    # --- maintenance (export, numbering, diagnostic) ------------------------------------------------------------------
    def last_school_copy(self, school_id: UUID):
        return self._one("""SELECT occurred_at AS created_at, new_json FROM audit_events WHERE school_id=:sid AND action IN ('SCHOOL_DATA_EXPORTED','SCHOOL_DATA_EXPORT_TESTED')
            ORDER BY occurred_at DESC LIMIT 1""", sid=str(school_id)).mappings().first()

    def identity_row(self, school_id: UUID, columns: str):
        return self._one(f"SELECT {columns} FROM schools WHERE id = :sid", sid=str(school_id)).mappings().first()

    def table_rows(self, table: str, school_id: UUID) -> list[dict[str, Any]] | None:
        """Rows of one table for this school, or None when the table is absent or not readable (savepoint: the export goes on)."""
        sp = self.connection.begin_nested()
        try:
            rows = [dict(r) for r in self._one(f'SELECT * FROM "{table}" WHERE school_id = :sid', sid=str(school_id)).mappings().all()]
            sp.commit()
            return rows
        except Exception:  # noqa: BLE001 — absent table / column / privilege: reported in the manifest
            sp.rollback()
            return None

    def table_count(self, table: str, school_id: UUID) -> int | None:
        sp = self.connection.begin_nested()
        try:
            n = int(self._one(f'SELECT count(*) FROM "{table}" WHERE school_id=:sid', sid=str(school_id)).scalar_one())
            sp.commit()
            return n
        except Exception:  # noqa: BLE001
            sp.rollback()
            return None

    def sequence_counters(self, school_id: UUID) -> dict[str, int]:
        return {r["namespace"]: int(r["current_value"]) for r in self._one(
            "SELECT namespace,current_value FROM school_sequence_counters WHERE school_id=:sid", sid=str(school_id)).mappings()}

    def last_receipt_number(self, school_id: UUID, year: int):
        return self._one("SELECT last_number FROM finance_receipt_sequences WHERE school_id=:sid AND year=:y", sid=str(school_id), y=year).scalar_one_or_none()

    def receipt_prefix(self, school_id: UUID):
        return self._one("SELECT receipt_prefix FROM school_print_settings WHERE school_id=:sid", sid=str(school_id)).scalar_one_or_none()

    def schema_version(self):
        sp = self.connection.begin_nested()
        try:
            schema = self._one("SELECT max(version) FROM schema_migrations").scalar_one_or_none()
            sp.commit()
            return schema
        except Exception:  # noqa: BLE001 — the tenant role may not read the migration table
            sp.rollback()
            return None

    def current_year(self, school_id: UUID):
        return self._one("SELECT label,status FROM academic_years WHERE school_id=:sid AND status IN ('ACTIVE','PREPARED') ORDER BY (status='ACTIVE') DESC, start_date DESC LIMIT 1",
                         sid=str(school_id)).mappings().first()

    def server_version(self):
        return self._one("SHOW server_version").scalar_one()

    def school_code(self, school_id: UUID):
        return self._one("SELECT code FROM schools WHERE id=:sid", sid=str(school_id)).scalar_one_or_none()
