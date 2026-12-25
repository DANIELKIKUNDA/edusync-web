"""The school as printed on its documents: contacts, motto, signatory, and the logo only when the school wants it. Pure."""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any


def with_preferences(school: dict[str, Any], preferences: Mapping[str, Any] | None) -> dict[str, Any]:
    """Without a logo key, a document is drawn exactly as for a school without logo."""
    if preferences is None:
        return school
    out = {**school, "motto": preferences["motto"], "signatory_name": preferences["signatory_name"], "signatory_title": preferences["signatory_title"]}
    if not preferences["show_logo"]:
        out["logo_object_key"] = None
    return out


def signatory_line(school: dict[str, Any]) -> str:
    """« Nom — Fonction », or an empty string when the school has not named a signatory."""
    return " — ".join(x.strip() for x in (school.get("signatory_name") or "", school.get("signatory_title") or "") if x and x.strip())


def contact_lines(school: dict[str, Any]) -> list[str]:
    lines = []
    address = " - ".join(str(v) for v in (school.get("address"), school.get("city"), school.get("province")) if v)
    if address:
        lines.append(address)
    contacts = " | ".join(p for p in (f"Tél. : {school['phone']}" if school.get("phone") else "",
                                      f"E-mail : {school['email']}" if school.get("email") else "") if p)
    if contacts:
        lines.append(contacts)
    return lines
