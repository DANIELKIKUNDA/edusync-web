"""The files a school keeps: safe names, where they are stored, what a logo may be, who reads the archive. Pure."""
from __future__ import annotations

import re
import unicodedata
from uuid import UUID

LOGO_MAX_BYTES = 1_048_576
LOGO_MIN_SIDE, LOGO_MAX_SIDE = 32, 4096
FORMATS = {"PDF": "application/pdf", "XLSX": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "CSV": "text/csv"}


def safe_file_name(name: str, *, max_len: int = 120) -> str:
    """ASCII, no path separators or control characters; keeps a readable name for downloads."""
    value = unicodedata.normalize("NFKD", name or "").encode("ascii", "ignore").decode("ascii")
    value = re.sub(r"[^A-Za-z0-9._ -]+", "_", value).strip(" ._") or "document"
    stem, dot, ext = value.rpartition(".")
    if dot and 1 <= len(ext) <= 5:
        return stem[: max_len - len(ext) - 1].strip(" ._") + "." + ext.lower()
    return value[:max_len]


def logo_format(data: bytes) -> tuple[str, str]:
    """Content is identified by its bytes, never by the declared type or file name."""
    if not data:
        raise ValueError("Fichier vide.")
    if len(data) > LOGO_MAX_BYTES:
        raise ValueError("Le logo dépasse 1 Mo.")
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        content_type, ext = "image/png", "png"
    elif data.startswith(b"\xff\xd8\xff"):
        content_type, ext = "image/jpeg", "jpg"
    else:
        raise ValueError("Format refusé : seuls les logos PNG ou JPEG sont acceptés.")
    return content_type, ext


def check_logo_size(width: int, height: int) -> None:
    if min(width, height) < LOGO_MIN_SIDE or max(width, height) > LOGO_MAX_SIDE:
        raise ValueError(f"Dimensions refusées : entre {LOGO_MIN_SIDE} et {LOGO_MAX_SIDE} pixels.")


def logo_key(school_id: UUID | str, sha256: str, ext: str) -> str:
    return f"schools/{school_id}/branding/logo-{sha256[:24]}.{ext}"


def own_logo_key(school: dict) -> str | None:
    """Only this school's own stored logo is ever read."""
    key, school_id = school.get("logo_object_key"), school.get("id")
    return str(key) if key and school_id and str(key).startswith(f"schools/{school_id}/branding/") else None


def document_keys(school_id: UUID | str, code: str, name: str, generation_id: UUID) -> tuple[str, str]:
    """(the document, whatever its versions; this version of it)"""
    folder = f"schools/{school_id}/documents/{safe_file_name(code)}"
    return f"{folder}/{name}", f"{folder}/{generation_id}-{name}"


def is_document_of(key: str, school_id: UUID | str) -> bool:
    return key.startswith(f"schools/{school_id}/documents/")


def school_wide_capabilities(actor) -> list[str]:
    """Only explicit SCHOOL grants authorize reading school-wide archives."""
    out = []
    for cap in actor.permissions:
        scopes = actor.scopes_for(cap)
        if any(t == "SCHOOL" for t, _ in scopes):
            out.append(cap)
    return sorted(out)
