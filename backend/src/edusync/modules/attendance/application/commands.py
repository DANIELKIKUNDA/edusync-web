"""Make a call, correct it, set the school days."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from typing import Any
from uuid import UUID

from edusync.modules.attendance.application.rights import Member
from edusync.modules.attendance.domain.absence import Excuse, check_cover, reason_text
from edusync.modules.attendance.domain.roll import check_moment, correction, marks_of
from edusync.modules.attendance.domain.school_days import AttendanceError, DayOff, check_twice
from edusync.modules.attendance.ports.register import ClassRoom, Register, Trail


class AlreadyCalled(ValueError):
    pass


@dataclass(frozen=True, slots=True)
class MakeCall:
    class_id: UUID
    day: date
    moment: str
    shown: list[str]
    absent: list[str]
    late: list[str]
    taken_at: datetime


@dataclass(frozen=True, slots=True)
class CorrectCall:
    class_id: UUID
    day: date
    moment: str
    student_id: UUID
    status: str
    reason: str


@dataclass(frozen=True, slots=True)
class ExcusePupil:
    class_id: UUID
    student_id: UUID
    starts_on: date
    ends_on: date
    reason: str
    note: str


def _room(register: Register, member: Member, class_id: UUID, day: date) -> ClassRoom:
    room = next((r for r in register.classes(day) if r.id == str(class_id)), None)
    if room is None or not member.access(room).may_see:
        raise LookupError("Classe introuvable dans votre périmètre")
    return room


@dataclass(slots=True)
class CallHandler:
    register: Register
    trail: Trail
    member: Member
    today: date

    def make(self, c: MakeCall) -> dict[str, Any]:
        room = _room(self.register, self.member, c.class_id, c.day)
        check_moment(self.register.days(), room.section_code, c.day, c.moment, self.today, self.member.access(room))
        marks = marks_of(c.moment, c.shown, c.absent, c.late, {p.student_id for p in self.register.members(room.id) if p.present_on_list(c.day)})
        roll_id = self.register.keep(room.id, c.day, c.moment, marks, c.taken_at)
        if roll_id is None:
            by = (self.register.roll(room.id, c.day, c.moment) or {}).get("taken_by") or "une autre personne"
            raise AlreadyCalled(f"L’appel de {room.label} est déjà fait par {by}. Ouvrez-le pour corriger un élève.")
        counts = {s: sum(1 for v in marks.values() if v == s) for s in ("PRESENT", "ABSENT", "LATE")}
        self.trail.record("ATTENDANCE_CALL_MADE", "AttendanceRoll", roll_id, {"class": room.label, "day": c.day, "moment": c.moment, **counts})
        return {"id": roll_id, "class_id": room.id, "day": c.day.isoformat(), "moment": c.moment,
                "present": counts["PRESENT"], "absent": counts["ABSENT"], "late": counts["LATE"]}

    def correct(self, c: CorrectCall) -> dict[str, Any]:
        room = _room(self.register, self.member, c.class_id, c.day)
        check_moment(self.register.days(), room.section_code, c.day, c.moment, self.today, self.member.access(room))
        roll = self.register.roll(room.id, c.day, c.moment)
        if roll is None:
            raise LookupError("L’appel n’est pas encore fait")
        student = str(c.student_id)
        old = next((m["status"] for m in self.register.marks([roll["id"]]) if m["student_id"] == student), None)
        reason = correction(c.moment, old, c.status, c.reason)
        if old != c.status:
            self.register.correct(roll["id"], student, old, c.status, reason)
            self.trail.record("ATTENDANCE_CALL_CORRECTED", "AttendanceRoll", roll["id"],
                              {"student_id": student, "day": c.day, "moment": c.moment, "old": old, "new": c.status, "reason": reason})
        return {"student_id": student, "status": c.status}


@dataclass(slots=True)
class AbsenceHandler:
    """Justify an absence; name who calls the roll when the titular is absent."""
    register: Register
    trail: Trail
    member: Member
    today: date

    def excuse(self, c: ExcusePupil) -> dict[str, Any]:
        room, student = self._pupil(c.class_id, c.student_id)
        days = self.register.days()
        e = Excuse.of(c.starts_on, c.ends_on, c.reason, c.note, days.year_start, days.year_end)
        kept = self.register.excuse(student, e)
        self.trail.record("ATTENDANCE_ABSENCE_JUSTIFIED", "AttendanceExcuse", kept,
                          {"student_id": student, "class": room.label, "from": e.starts_on, "to": e.ends_on, "reason": e.reason})
        return {"id": kept, "student_id": student, "reason": reason_text(e.reason, e.note), "until": e.ends_on.isoformat()}

    def withdraw_excuse(self, class_id: UUID, student_id: UUID, excuse_id: UUID) -> None:
        _, student = self._pupil(class_id, student_id)
        if not self.register.withdraw_excuse(excuse_id, student):
            raise LookupError("Justification introuvable")
        self.trail.record("ATTENDANCE_JUSTIFICATION_WITHDRAWN", "AttendanceExcuse", excuse_id, {"student_id": student})

    def entrust(self, class_id: UUID, membership_id: UUID, starts_on: date, ends_on: date) -> None:
        room, days = self._entrusted(class_id), self.register.days()
        check_cover(starts_on, ends_on, self.today, days.year_start, days.year_end)
        name = next((p["name"] for p in self.register.callers() if p["membership_id"] == str(membership_id)), None)
        if name is None:
            raise AttendanceError("Cette personne ne peut pas faire l’appel dans cette école.")
        kept = self.register.entrust(room.id, membership_id, starts_on, ends_on)
        self.trail.record("ATTENDANCE_CALLS_ENTRUSTED", "AttendanceCover", kept, {"class": room.label, "to": name, "from": starts_on, "until": ends_on})

    def take_back(self, class_id: UUID, cover_id: UUID) -> None:
        room = self._entrusted(class_id)
        if not self.register.withdraw_cover(room.id, cover_id):
            raise LookupError("Remplacement introuvable")
        self.trail.record("ATTENDANCE_CALLS_TAKEN_BACK", "AttendanceCover", cover_id, {"class": room.label})

    def _pupil(self, class_id: UUID, student_id: UUID) -> tuple[ClassRoom, str]:
        room = _room(self.register, self.member, class_id, self.today)
        if not self.member.access(room).may_call:
            raise PermissionError("L’absence est justifiée par le titulaire de la classe, son remplaçant ou la direction.")
        if str(student_id) not in {p.student_id for p in self.register.members(room.id) if p.present_on_list(self.today)}:
            raise LookupError("Élève introuvable dans cette classe")
        return room, str(student_id)

    def _entrusted(self, class_id: UUID) -> ClassRoom:
        room = _room(self.register, self.member, class_id, self.today)
        if not self.member.may_entrust(room):
            raise PermissionError("La direction choisit qui remplace le titulaire.")
        return room


@dataclass(slots=True)
class SchoolDaysHandler:
    register: Register
    trail: Trail

    def choose(self, saturday: bool, twice: list[str]) -> None:
        sections = check_twice(twice)
        school_id = self.register.save_settings(saturday, sections)
        self.trail.record("ATTENDANCE_DAYS_CHOSEN", "School", school_id, {"saturday": saturday, "twice": sorted(sections)})

    def close(self, label: str, starts_on: date, ends_on: date) -> None:
        days = self.register.days()
        self._add(DayOff.of(label, starts_on, ends_on, days.year_start, days.year_end))

    def close_legal_holidays(self) -> int:
        """Those of the year not yet covered, in one touch."""
        wanted = self.register.days().missing_holidays()
        if not wanted:
            raise AttendanceError("Les jours fériés sont déjà enregistrés.")
        for d in wanted:
            self._add(d)
        return len(wanted)

    def reopen(self, day_off_id: UUID) -> None:
        label = self.register.withdraw_day_off(day_off_id)
        if label is None:
            raise LookupError("Congé introuvable")
        self.trail.record("ATTENDANCE_DAY_OFF_WITHDRAWN", "AttendanceClosure", day_off_id, {"label": label})

    def _add(self, d: DayOff) -> None:
        kept = self.register.add_day_off(d)
        self.trail.record("ATTENDANCE_DAY_OFF_ADDED", "AttendanceClosure", kept, {"label": d.label, "from": d.starts_on, "to": d.ends_on})
