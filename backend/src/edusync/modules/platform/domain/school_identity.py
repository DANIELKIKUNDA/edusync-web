"""Identity of a school as the platform records it: name, province, city, telephone, contact, code."""
from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable, Mapping
from typing import Any

from edusync.shared.domain.errors import RuleViolation

# The 26 provinces of the DR Congo (constitution of 2006, effective 2015). Stored as written here (stable value).
RDC_PROVINCES = (
    "Bas-Uele", "Équateur", "Haut-Katanga", "Haut-Lomami", "Haut-Uele", "Ituri", "Kasaï", "Kasaï-Central", "Kasaï-Oriental",
    "Kinshasa", "Kongo-Central", "Kwango", "Kwilu", "Lomami", "Lualaba", "Mai-Ndombe", "Maniema", "Mongala", "Nord-Kivu",
    "Nord-Ubangi", "Sankuru", "Sud-Kivu", "Sud-Ubangi", "Tanganyika", "Tshopo", "Tshuapa",
)
# Chef-lieu of each province (official): the only cities proposed by default; any other locality can be typed.
PROVINCE_CAPITALS = {
    "Bas-Uele": "Buta", "Équateur": "Mbandaka", "Haut-Katanga": "Lubumbashi", "Haut-Lomami": "Kamina", "Haut-Uele": "Isiro",
    "Ituri": "Bunia", "Kasaï": "Tshikapa", "Kasaï-Central": "Kananga", "Kasaï-Oriental": "Mbuji-Mayi", "Kinshasa": "Kinshasa",
    "Kongo-Central": "Matadi", "Kwango": "Kenge", "Kwilu": "Bandundu", "Lomami": "Kabinda", "Lualaba": "Kolwezi",
    "Mai-Ndombe": "Inongo", "Maniema": "Kindu", "Mongala": "Lisala", "Nord-Kivu": "Goma", "Nord-Ubangi": "Gbadolite",
    "Sankuru": "Lusambo", "Sud-Kivu": "Bukavu", "Sud-Ubangi": "Gemena", "Tanganyika": "Kalemie", "Tshopo": "Kisangani",
    "Tshuapa": "Boende",
}
IDENTITY = ("name", "province", "city", "address", "email", "phone", "contact_name", "contact_function", "contact_phone", "contact_email")


def _fold(value: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", value) if not unicodedata.combining(c)).lower().replace(" ", "").replace("-", "")


def normalize_province(value: str | None) -> str | None:
    """Canonical province name from the reference list (accents, case, spaces, hyphens tolerated), else ValueError."""
    if value is None or not value.strip():
        return None
    wanted = _fold(value)
    for p in RDC_PROVINCES:
        if _fold(p) == wanted:
            return p
    raise ValueError("Province inconnue : choisissez l’une des 26 provinces de la RDC.")


def normalize_phone(value: str | None) -> str | None:
    """Canonical E.164. DR Congo numbers (+243 then 9 digits) accept 0XXXXXXXXX, 243..., +243..., spaces, dots, dashes;
    other countries must be written with their + prefix. Raises ValueError for anything else."""
    if value is None or not value.strip():
        return None
    raw = value.strip()
    digits = re.sub(r"\D", "", raw)
    if raw.startswith("+") and not raw.startswith("+243"):
        if 8 <= len(digits) <= 15:
            return "+" + digits
        raise ValueError("Numéro de téléphone invalide.")
    if digits.startswith("00243"):
        digits = digits[5:]
    elif digits.startswith("243"):
        digits = digits[3:]
    elif digits.startswith("0"):
        digits = digits[1:]
    if len(digits) != 9 or digits[0] not in "89":
        raise ValueError("Numéro RDC invalide : 9 chiffres après +243 (ex. : +243 81 234 5678).")
    return "+243" + digits


def format_phone(canonical: str | None) -> str | None:
    if not canonical:
        return canonical
    m = re.fullmatch(r"\+243(\d{2})(\d{3})(\d{4})", canonical)
    return f"+243 {m.group(1)} {m.group(2)} {m.group(3)}" if m else canonical


def clean_identity(typed: Mapping[str, Any]) -> dict[str, str | None]:
    """Trimmed and normalised (province of the reference list, telephones in E.164); refused in plain words."""
    out = {k: (typed.get(k) or "").strip() or None for k in IDENTITY}
    try:
        out |= {"province": normalize_province(out["province"]), "phone": normalize_phone(out["phone"]), "contact_phone": normalize_phone(out["contact_phone"])}
    except ValueError as exc:
        raise RuleViolation(str(exc), 422) from exc
    if len(out["name"] or "") < 2:
        raise RuleViolation("Le nom de l’école est obligatoire.", 422)
    if not out["province"]:
        raise RuleViolation("La province est obligatoire.", 422)
    return out


def check_can_be_edited(status: str, version: int, expected: int) -> None:
    if status == "DISABLED":
        raise RuleViolation("Une école désactivée ne se modifie pas depuis la plateforme.")
    if version != expected:
        raise RuleViolation("Cette école a été modifiée entre-temps : rechargez la fiche.")


def school_code(number: int) -> str:
    return "EDS-" + str(number).zfill(6)


def cities(province: str | None, used: Iterable[str]) -> list[str]:
    """Chef-lieu of the province, then the localities its schools already use (never an invented list), each once."""
    out: dict[str, str] = {}
    for city in ([PROVINCE_CAPITALS[province]] if province else []) + list(used):
        out.setdefault(city.lower(), city)
    return list(out.values())
