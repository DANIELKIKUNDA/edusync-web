"""Why a pupil is absent, and who calls the roll when the titular is absent (owner, 2026-12-24). Pure rules."""
from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date

from edusync.modules.attendance.domain.school_days import AttendanceError, days_between

REASONS = {"SICK": "Maladie", "BEREAVEMENT": "Deuil", "FAMILY": "Raison familiale", "PERMISSION": "Permission de la direction",
           "FEES": "Renvoi pour frais", "OTHER": "Autre motif"}
LONGEST_EXCUSE = 60          # days
LONGEST_COVER = 120


@dataclass(frozen=True, slots=True)
class Excuse:
    """The absences of these days are justified; a day the pupil came anyway changes nothing."""
    starts_on: date
    ends_on: date
    reason: str
    note: str

    @classmethod
    def of(cls, starts_on: date, ends_on: date, reason: str, note: str, year_start: date, year_end: date) -> Excuse:
        if reason not in REASONS:
            raise AttendanceError("Choisissez le motif de l’absence.")
        clean = " ".join((note or "").split())[:200]
        if reason == "OTHER" and len(clean) < 3:
            raise AttendanceError("Écrivez le motif de l’absence.")
        _period(starts_on, ends_on, LONGEST_EXCUSE, year_start, year_end)
        return cls(starts_on, ends_on, reason, clean)


def check_cover(starts_on: date, ends_on: date, today: date, year_start: date, year_end: date) -> None:
    if ends_on < today:
        raise AttendanceError("Ce remplacement est déjà passé.")
    _period(starts_on, ends_on, LONGEST_COVER, year_start, year_end)


def reason_text(reason: str, note: str | None) -> str:
    label = REASONS.get(reason, reason)
    return note if reason == "OTHER" and note else f"{label} ({note})" if note else label


@dataclass(frozen=True, slots=True)
class Justified:
    """The absences of a pupil these days have a reason."""
    student_id: str
    starts_on: date
    ends_on: date
    text: str


def reasons_by_day(noted: Iterable[Justified], since: date, until: date) -> dict[tuple[str, date], str]:
    """(pupil, day) → the reason. `noted`: the latest first; the latest one wins."""
    out: dict[tuple[str, date], str] = {}
    for e in noted:
        for d in days_between(max(since, e.starts_on), min(until, e.ends_on)):
            out.setdefault((e.student_id, d), e.text)
    return out


def _period(starts_on: date, ends_on: date, longest: int, year_start: date, year_end: date) -> None:
    if ends_on < starts_on:
        raise AttendanceError("Le dernier jour est avant le premier jour.")
    if starts_on < year_start or ends_on > year_end:
        raise AttendanceError("Ces jours sont hors de l’année scolaire.")
    if (ends_on - starts_on).days >= longest:
        raise AttendanceError(f"Au plus {longest} jours à la fois.")
