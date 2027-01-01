"""What each device says about the work it keeps without network (owner, 31/12/2026, robot hors connexion).

An operation made offline lives on the device until the network returns; the server could not see it, so the
« Synchronisation » screen showed 0 while a cashier's phone held payments, and a payment the server refused on replay
stayed on that phone only. Each installation of the app now reports a SNAPSHOT of its own queue: how many operations
wait, since when, and the refusals still to settle with their reason. A snapshot replaces the previous one, so a refusal
settled on the device (retried, set aside) disappears from the school's list by itself.

An installation is not an authorization: it is the copy of the app on one browser or phone. It may be linked to a device
the school authorized (« Autoriser cet appareil »). Pure rules: no storage, no clock of its own.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from uuid import UUID

MAX_PENDING = 100_000
MAX_REFUSALS = 200
LABEL_MAX = 160
REASON_MAX = 300
OPERATION_KEY_MAX = 180
CLOCK_SKEW = timedelta(hours=26)          # a phone's clock may be a day off; further than that, the date is not believed
SILENT_AFTER = timedelta(hours=24)        # work kept on a device that has not spoken for a day needs a look


class InvalidDeviceReport(ValueError):
    """A report the server does not accept as it is."""


def _text(value: str, limit: int, what: str) -> str:
    cleaned = " ".join((value or "").split())
    if not cleaned:
        raise InvalidDeviceReport(f"{what} obligatoire")
    return cleaned[:limit]


@dataclass(frozen=True, slots=True)
class Refusal:
    """An operation the server refused on replay and that still waits on the device for a decision."""
    operation_key: str
    label: str
    reason: str
    made_at: datetime | None


@dataclass(frozen=True, slots=True)
class DeviceReport:
    installation_id: UUID
    label: str
    pending: int
    oldest_pending_at: datetime | None
    last_sync_at: datetime | None
    refusals: tuple[Refusal, ...]
    device_id: UUID | None = None


def _believable(moment: datetime | None, now: datetime) -> datetime | None:
    if moment is None:
        return None
    if moment.tzinfo is None:
        raise InvalidDeviceReport("Les dates doivent porter leur fuseau horaire")
    return moment if moment <= now + CLOCK_SKEW else None


def build_report(*, installation_id: UUID, label: str, pending: int, oldest_pending_at: datetime | None,
                 last_sync_at: datetime | None, refusals: list[dict], device_id: UUID | None, now: datetime) -> DeviceReport:
    """Checks a snapshot sent by a device: bounded numbers, short texts, one line per refused operation."""
    if not 0 <= pending <= MAX_PENDING:
        raise InvalidDeviceReport(f"Nombre d’opérations en attente invalide (0 à {MAX_PENDING})")
    if len(refusals) > MAX_REFUSALS:
        raise InvalidDeviceReport(f"Au plus {MAX_REFUSALS} opérations refusées par appareil")
    seen: set[str] = set()
    lines: list[Refusal] = []
    for item in refusals:
        key = _text(str(item.get("operation_key", "")), OPERATION_KEY_MAX, "La référence de l’opération")
        if key in seen:
            continue
        seen.add(key)
        lines.append(Refusal(operation_key=key, label=_text(str(item.get("label", "")), LABEL_MAX, "Le libellé de l’opération"),
                             reason=_text(str(item.get("reason") or "Refusée par le serveur"), REASON_MAX, "La raison du refus"),
                             made_at=_believable(item.get("made_at"), now)))
    oldest = _believable(oldest_pending_at, now) if pending else None
    return DeviceReport(installation_id=installation_id, label=_text(label, LABEL_MAX, "Le nom de l’appareil"), pending=pending,
                        oldest_pending_at=oldest, last_sync_at=_believable(last_sync_at, now), refusals=tuple(lines),
                        device_id=device_id)


def device_state(*, pending: int, open_refusals: int, reported_at: datetime, now: datetime) -> str:
    """What the school sees for one device: REFUSED (a decision is needed), SILENT (work kept, no news for a day),
    WAITING (work kept, will leave by itself) or SYNCED."""
    if open_refusals:
        return "REFUSED"
    if pending and now - reported_at > SILENT_AFTER:
        return "SILENT"
    return "WAITING" if pending else "SYNCED"
