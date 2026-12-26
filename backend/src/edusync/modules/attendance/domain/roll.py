"""One roll call, and who may make it (owner, 2026-12-24). Pure rules."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from edusync.modules.attendance.domain.school_days import ENTRY, EXIT, AttendanceError, SchoolDays

PRESENT, ABSENT, LATE = "PRESENT", "ABSENT", "LATE"
TITULAR_DAYS_BACK = 7        # a forgotten call is still made within the week; later, the direction does it


@dataclass(frozen=True, slots=True)
class Access:
    """What a member may do in one class."""
    titular: bool            # titular of the class, or replacing him that day, with the right to call
    directs: bool            # director whose scope covers the class, with the right to call
    reads: bool              # follows the class

    @property
    def may_call(self) -> bool:
        return self.titular or self.directs

    @property
    def may_see(self) -> bool:
        return self.may_call or self.reads


@dataclass(frozen=True, slots=True)
class Roll:
    id: str
    class_id: str
    day: date
    moment: str


@dataclass(frozen=True, slots=True)
class Mark:
    roll_id: str
    student_id: str
    name: str
    status: str


def too_late(access: Access, day: date, today: date) -> bool:
    return not access.directs and (today - day).days > TITULAR_DAYS_BACK


def check_moment(days: SchoolDays, section_code: str, day: date, moment: str, today: date, access: Access) -> None:
    if not access.may_call:
        raise PermissionError("L’appel est fait par le titulaire de la classe, son remplaçant ou la direction.")
    if day > today:
        raise AttendanceError("L’appel ne se fait pas à l’avance.")
    why = days.closed(day)
    if why:
        raise AttendanceError(f"Pas d’appel ce jour : {why}.")
    if moment not in days.moments(section_code):
        raise AttendanceError("Cette classe fait un seul appel par jour." if moment == EXIT else "Moment inconnu.")
    if too_late(access, day, today):
        raise AttendanceError(f"Plus de {TITULAR_DAYS_BACK} jours : demandez à la direction.")


def marks_of(moment: str, shown: list[str], absent: list[str], late: list[str], in_class: set[str]) -> dict[str, str]:
    """Everybody shown is present unless said otherwise. A pupil who joined the class after the list was shown was not called;
    one who left meanwhile is dropped."""
    away, behind = set(absent), set(late)
    if away & behind:
        raise AttendanceError("Un élève est absent ou en retard, pas les deux.")
    if moment != ENTRY and behind:
        raise AttendanceError("Le retard se note à l’appel de l’entrée.")
    if (away | behind) - set(shown):
        raise AttendanceError("La liste envoyée n’est pas complète. Rouvrez l’appel.")
    marks = {p: ABSENT if p in away else LATE if p in behind else PRESENT for p in shown if p in in_class}
    if not marks:
        raise AttendanceError("Aucun élève à appeler dans cette classe.")
    return marks


def correction(moment: str, old: str | None, new: str, reason: str) -> str:
    """The cleaned reason of a correction."""
    if new not in (PRESENT, ABSENT, LATE):
        raise AttendanceError("État inconnu.")
    if old is None:
        raise LookupError("Cet élève n’était pas dans cet appel")
    if moment != ENTRY and new == LATE:
        raise AttendanceError("Le retard se note à l’appel de l’entrée.")
    clean = " ".join((reason or "").split())
    if len(clean) < 3:
        raise AttendanceError("Dites pourquoi vous corrigez.")
    return clean[:200]
