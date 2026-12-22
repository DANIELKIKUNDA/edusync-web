"""Documents on PostgreSQL: the school's logo record, the archive of generated documents (history, signed-link checks),
the classes of the import template and the identity printed on every PDF.

The documents routes and services ask; only this adapter speaks SQL (architecture of 20/12/2026)."""
from __future__ import annotations

from typing import Any
from uuid import UUID

from sqlalchemy import bindparam, text


class PostgresDocumentShelf:
    def __init__(self, connection):
        self.connection = connection

    def template_classes(self, school_id: UUID, academic_year_id: UUID, *, schoolwide: bool, sections: list[str], class_codes: list[str]) -> list[str]:
        """Enabled classes of the year, limited to the export capability's explicit SECTION / CLASS grants."""
        predicates = ["sc.school_id=:sid", "sc.academic_year_id=:y", "sc.enabled"]
        params: dict[str, Any] = {"sid": school_id, "y": academic_year_id}
        if not schoolwide:
            allowed = []
            if sections:
                allowed.append("upper(ss.code) IN :sections")
                params["sections"] = sections
            if class_codes:
                allowed.append("upper(sc.code) IN :class_codes")
                params["class_codes"] = class_codes
            predicates.append("(" + " OR ".join(allowed) + ")")
        stmt = text(f"""SELECT sc.code FROM school_classes sc
            JOIN school_sections ss ON ss.id=sc.section_id
            WHERE {' AND '.join(predicates)} ORDER BY sc.code""")
        if sections and not schoolwide:
            stmt = stmt.bindparams(bindparam("sections", expanding=True))
        if class_codes and not schoolwide:
            stmt = stmt.bindparams(bindparam("class_codes", expanding=True))
        return [row[0] for row in self.connection.execute(stmt, params).all()]

    # --- logo ---------------------------------------------------------------------------------------------------------
    def locked_logo(self, school_id: UUID):
        return self.connection.execute(text("SELECT logo_object_key,logo_sha256,version FROM school_branding WHERE school_id=:s FOR UPDATE"), {"s": str(school_id)}).mappings().first()

    def save_logo(self, *, school_id: UUID, key: str, content_type: str, digest: str, size: int, user_id: UUID) -> None:
        self.connection.execute(text("""INSERT INTO school_branding(school_id,logo_object_key,logo_content_type,logo_sha256,logo_byte_size,updated_by)
            VALUES(:s,:k,:ct,:h,:n,:u) ON CONFLICT(school_id) DO UPDATE SET logo_object_key=EXCLUDED.logo_object_key,logo_content_type=EXCLUDED.logo_content_type,
            logo_sha256=EXCLUDED.logo_sha256,logo_byte_size=EXCLUDED.logo_byte_size,updated_by=EXCLUDED.updated_by,updated_at=now(),version=school_branding.version+1"""),
            {"s": str(school_id), "k": key, "ct": content_type, "h": digest, "n": size, "u": str(user_id)})

    def logo(self, school_id: UUID):
        return self.connection.execute(text("SELECT logo_object_key,logo_content_type,logo_sha256 FROM school_branding WHERE school_id=:s"), {"s": str(school_id)}).mappings().first()

    # --- archive --------------------------------------------------------------------------------------------------------
    def history_mine(self, school_id: UUID, user_id: UUID, *, limit: int, offset: int):
        return self.connection.execute(text("""SELECT g.id,g.document_code,g.format,g.title,g.byte_size,g.generated_at updated_at,g.file_name,u.full_name generated_by,
              (SELECT count(*) FROM generated_documents h WHERE h.school_id=g.school_id AND h.logical_key=g.logical_key) generations
            FROM generated_documents g LEFT JOIN users u ON u.id=g.generated_by
            WHERE g.school_id=:s AND g.generated_by=:u
            ORDER BY g.generated_at DESC,g.id LIMIT :l OFFSET :o"""),
            {"s": str(school_id), "u": str(user_id), "l": limit, "o": offset}).mappings().all()

    def history_school(self, school_id: UUID, user_id: UUID, capabilities: list[str], *, limit: int, offset: int):
        return self.connection.execute(text("""SELECT c.latest_generation_id id,c.document_code,c.format,c.title,c.byte_size,c.updated_at,g.file_name,u.full_name generated_by,
              (SELECT count(*) FROM generated_documents h WHERE h.school_id=c.school_id AND h.logical_key=c.logical_key) generations
            FROM current_documents c JOIN generated_documents g ON g.id=c.latest_generation_id AND g.school_id=c.school_id LEFT JOIN users u ON u.id=c.updated_by
            WHERE c.school_id=:s AND (g.generated_by=:u OR g.required_capability=ANY(CAST(:caps AS text[])))
            ORDER BY c.updated_at DESC,c.logical_key LIMIT :l OFFSET :o"""),
            {"s": str(school_id), "u": str(user_id), "caps": capabilities, "l": limit, "o": offset}).mappings().all()

    def can_open(self, school_id: UUID, generation_id: UUID, user_id: UUID, capabilities: list[str]) -> bool:
        return self.connection.execute(text("SELECT 1 FROM generated_documents WHERE school_id=:s AND id=:id AND (generated_by=:u OR required_capability=ANY(CAST(:caps AS text[])))"),
                                       {"s": str(school_id), "id": str(generation_id), "u": str(user_id), "caps": capabilities}).first() is not None

    def link_member(self, school_id: str, user_id: str) -> bool:
        """The account, its membership and the school must all still be active (a disabled account closes its links at once)."""
        return self.connection.execute(text("""SELECT 1 FROM school_memberships m JOIN schools s ON s.id=m.school_id JOIN users u ON u.id=m.user_id
            WHERE m.user_id=:u AND m.school_id=:s AND m.active AND s.status='ACTIVE' AND u.active"""), {"u": user_id, "s": school_id}).first() is not None

    def generated(self, school_id: str, document_id: str):
        return self.connection.execute(text("SELECT object_key,content_type,file_name,format,generated_by,required_capability FROM generated_documents WHERE school_id=:s AND id=:id"),
                                       {"s": school_id, "id": document_id}).mappings().first()

    def active_membership(self, school_id: str, user_id: str):
        row = self.connection.execute(text("SELECT id FROM school_memberships WHERE school_id=:s AND user_id=:u AND active LIMIT 1"), {"s": school_id, "u": user_id}).first()
        return None if row is None else row[0]


def record_generation(conn, params: dict[str, Any]) -> None:
    """Index one archived document and make it the current version of its logical key."""
    conn.execute(text("""INSERT INTO generated_documents(id,school_id,academic_year_id,document_code,format,title,object_key,logical_key,sha256,byte_size,
        filters_json,generated_by,content_type,file_name,required_capability) VALUES(:id,:sid,:y,:code,:fmt,:title,:key,:logical,:sha,:size,CAST(:filters AS jsonb),:uid,:ct,:fn,:cap)"""), params)
    conn.execute(text("""INSERT INTO current_documents(school_id,logical_key,latest_generation_id,document_code,format,title,object_key,sha256,byte_size,academic_year_id,updated_by,updated_at)
        VALUES(:sid,:logical,:id,:code,:fmt,:title,:key,:sha,:size,:y,:uid,now())
        ON CONFLICT(school_id,logical_key) DO UPDATE SET latest_generation_id=EXCLUDED.latest_generation_id,title=EXCLUDED.title,object_key=EXCLUDED.object_key,
          sha256=EXCLUDED.sha256,byte_size=EXCLUDED.byte_size,updated_by=EXCLUDED.updated_by,updated_at=now()"""), params)


def record_official_pdf(conn, params: dict[str, Any]) -> None:
    conn.execute(text("""INSERT INTO generated_documents(id,school_id,document_code,format,title,object_key,logical_key,sha256,byte_size,
        filters_json,generated_by,content_type,file_name,required_capability)
        VALUES(:id,:sid,:code,'PDF',:title,:key,:logical,:sha,:size,'{}'::jsonb,:uid,:ct,:fn,:cap)"""), params)
    conn.execute(text("""INSERT INTO current_documents(school_id,logical_key,latest_generation_id,document_code,format,title,object_key,sha256,byte_size,updated_by,updated_at)
        VALUES(:sid,:logical,:id,:code,'PDF',:title,:key,:sha,:size,:uid,now())
        ON CONFLICT(school_id,logical_key) DO UPDATE SET latest_generation_id=EXCLUDED.latest_generation_id,title=EXCLUDED.title,
          object_key=EXCLUDED.object_key,sha256=EXCLUDED.sha256,byte_size=EXCLUDED.byte_size,updated_by=EXCLUDED.updated_by,updated_at=now()"""), params)


def school_identity_row(conn, school_id):
    return conn.execute(text("""SELECT s.id, s.name, s.code, s.email, s.phone, s.address, s.city, s.province, b.logo_object_key
          FROM schools s LEFT JOIN school_branding b ON b.school_id = s.id WHERE s.id = :sid"""), {"sid": str(school_id)}).mappings().first()


def document_preferences_row(conn, school_id):
    return conn.execute(text("""SELECT s.motto, p.signatory_name, p.signatory_title, coalesce(p.show_school_logo, true) AS show_logo
          FROM schools s LEFT JOIN school_print_settings p ON p.school_id = s.id WHERE s.id = :sid"""), {"sid": str(school_id)}).mappings().first()
