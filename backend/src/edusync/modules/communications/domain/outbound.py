"""A message that leaves the school: who receives it, by which channel, what it costs in SMS. Pure rules."""
from __future__ import annotations

import hashlib
import json
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import Any
from uuid import UUID

from edusync.modules.communications.domain.models import sms_segments

MAX_SMS_CHARS = 400            # Orange bills up to 400 characters (3 units); longer texts are refused before sending
MAX_ATTACHMENT = 5 * 1024 * 1024
CHANNELS = ("SMS", "EMAIL", "PUSH")
AUDIENCES = {"INDIVIDUAL": "Choisissez l'élève destinataire", "CLASS": "Choisissez la classe", "SECTION": "Choisissez la section", "SCHOOL": None}


def e164(phone: str | None) -> str | None:
    """Strict E.164 (+ and 8 to 15 digits) or None. Normalisation is done at data entry (schooling.normalized_phone)."""
    if not phone:
        return None
    p = phone.strip().replace(" ", "")
    return p if p.startswith("+") and p[1:].isdigit() and 8 <= len(p) - 1 <= 15 else None


def sms_units(body: str) -> int:
    """Billable units of one SMS: the larger of the GSM/Unicode segment count and Orange's documented character
    bands (1-160 -> 1, 161-320 -> 2, 321-400 -> 3). Reserved before sending, consumed when the provider accepts."""
    n = len(body or "")
    bands = 1 if n <= 160 else 2 if n <= 320 else 3
    return max(sms_segments(body or ""), bands)


@dataclass(frozen=True)
class Recipient:
    kind: str                      # GUARDIAN | USER
    ref: UUID
    display_name: str | None = None
    phone: str | None = None
    email: str | None = None
    user_id: UUID | None = None
    target_school_id: UUID | None = None   # platform message to a school user: push to that school's devices only

    @property
    def address(self) -> str | None:
        return (self.email or "").strip().lower() or None


@dataclass(frozen=True, slots=True)
class Phones:
    """The numbers of an audience: each valid number once."""
    valid: tuple[str, ...]
    invalid: int
    duplicates: int


def phones(recipients: Iterable[Recipient]) -> Phones:
    numbers = [e164(r.phone) for r in recipients]
    valid = [n for n in numbers if n]
    unique = tuple(dict.fromkeys(valid))
    return Phones(unique, len(numbers) - len(valid), len(valid) - len(unique))


# --- audience ------------------------------------------------------------------------------------------------------
def audience(kind: str, ref: UUID | None) -> str:
    kind = kind.upper()
    if kind not in AUDIENCES:
        raise ValueError("Audience inconnue")
    if AUDIENCES[kind] and not ref:
        raise ValueError(AUDIENCES[kind])
    return kind


@dataclass(frozen=True, slots=True)
class SenderReach:
    """Section-scoped roles only reach their sections (scope value = section code, e.g. SECONDAIRE); a capability
    granted without scope rows is school-wide."""
    sections: frozenset[str] | None = None        # None = the whole school

    @classmethod
    def of(cls, scopes: Collection[tuple[str, str | None]]) -> SenderReach:
        if not scopes or any(t == "SCHOOL" for t, _ in scopes):
            return cls()
        return cls(frozenset(str(v).upper() for t, v in scopes if t == "SECTION" and v))

    def covers(self, section: str | None) -> bool:
        return self.sections is None or (section or "").upper() in self.sections

    def check_target(self, target_sections: Iterable[str]) -> None:
        """A target OUTSIDE the sender's sections is refused before any guardian is read, instead of silently resolving an
        empty audience (certification 2026-10-30)."""
        if not any(self.covers(s) for s in target_sections):
            raise PermissionError("Audience hors de votre périmètre")

    def check_recipients(self, rows: Iterable[Mapping[str, Any]]) -> None:
        """A guardian may have children in several sections: every one of them must be within reach."""
        if not all(self.covers(s) for r in rows for s in (r.get("section_codes") or [r["section_code"]])):
            raise PermissionError("Destinataires hors de votre périmètre de section")


def families(recipients: Iterable[Recipient]) -> list[UUID]:
    """A parent has no account of the staff: his phone rings through EduSync Parents."""
    return [r.ref for r in recipients if r.kind == "GUARDIAN"]


def device_channels(channels: Sequence[str], recipient_kind: str) -> list[str]:
    """The channels sent one by one from the message itself."""
    return [c for c in channels if c != "PUSH" or recipient_kind != "GUARDIAN"]


def check_reached(channels: Sequence[str], parents: int) -> None:
    if list(channels) == ["PUSH"] and parents == 0:
        raise ValueError("Aucun de ces parents n’est encore entré dans EduSync Parents. Donnez-leur d’abord un code, ou choisissez un autre canal.")


# --- message -------------------------------------------------------------------------------------------------------
@dataclass(frozen=True, slots=True)
class Attachment:
    """One PDF per recipient's scope; it travels with the message and is read only to send."""
    name: str
    content_type: str
    data: bytes


@dataclass(frozen=True, slots=True)
class Message:
    kind: str
    channels: Sequence[str]
    body: str
    recipients: Sequence[Recipient]
    idempotency_key: str
    created_by: UUID | None = None
    subject: str | None = None
    audience_type: str = "INDIVIDUAL"
    audience_ref: UUID | None = None
    template_code: str | None = None
    link_path: str | None = None
    attachments: Sequence[Attachment] = ()
    secrets: Mapping[UUID, str] = field(default_factory=dict)       # recipient → single-use link, stored sealed

    def checked(self, school_id: UUID | None) -> Message:
        channels = [c for c in dict.fromkeys(ch.upper() for ch in self.channels) if c in CHANNELS]
        if not channels:
            raise ValueError("Aucun canal externe demandé")
        if "SMS" in channels and school_id is None:
            raise ValueError("Les SMS sont toujours rattachés à une école")
        if "SMS" in channels and len(self.body) > MAX_SMS_CHARS:
            raise ValueError(f"SMS limité à {MAX_SMS_CHARS} caractères")
        for a in self.attachments:
            if school_id is None or a.content_type != "application/pdf" or not a.data or len(a.data) > MAX_ATTACHMENT:
                raise ValueError("Pièce jointe refusée (PDF de 5 Mo au plus, message d’une école)")
        return replace(self, channels=channels, audience_type=self.audience_type.upper())

    @property
    def sms_cost(self) -> int:
        return sms_units(self.body) * len(phones(self.recipients).valid) if "SMS" in self.channels else 0


def fingerprint(recipients: Sequence[Recipient], channels: Sequence[str], body: str) -> str:
    """Binds a confirmation to what was previewed: a change of audience, channel or text requires a new preview."""
    h = hashlib.sha256()
    h.update(json.dumps(sorted(channels)).encode())
    h.update(body.encode("utf-8"))
    for r in sorted(recipients, key=lambda x: str(x.ref)):
        h.update(f"{r.kind}:{r.ref}:{r.phone}:{r.email}".encode())
    return h.hexdigest()[:32]


@dataclass(frozen=True, slots=True)
class Credit:
    balance: int = 0
    reserved: int = 0

    @property
    def available(self) -> int:
        return self.balance - self.reserved


def preview(recipients: Sequence[Recipient], channels: Sequence[str], body: str, credit: Credit) -> dict[str, Any]:
    """What will happen before confirmation: valid / invalid destinations, duplicates removed, SMS units and the
    wallet balance after sending. The same figures are recomputed at confirmation (never trusted from the client)."""
    sms, numbers = "SMS" in channels, phones(recipients)
    each = sms_units(body) if sms else 0
    units = each * len(numbers.valid)
    return {"recipients": len(recipients), "sms_valid": len(numbers.valid), "sms_invalid": numbers.invalid, "sms_duplicates_removed": numbers.duplicates,
            "email_valid": len({r.address for r in recipients if r.email and "@" in r.email}), "characters": len(body), "units_per_sms": each, "sms_units": units,
            "wallet_balance": credit.balance, "wallet_reserved": credit.reserved, "wallet_available": credit.available,
            "balance_after": credit.available - units, "sufficient": credit.available >= units, "too_long": sms and len(body) > MAX_SMS_CHARS,
            "fingerprint": fingerprint(recipients, channels, body)}
