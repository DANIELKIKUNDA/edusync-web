"""Make a call, correct it, set the school days."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from typing import Any
from uuid import UUID

from edusync.modules.attendance.application.rights import Member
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


def _room(register: Register, member: Member, class_id: UUID) -> ClassRoom:
    room = next((r for r in register.classes() if r.id == str(class_id)), None)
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
        room = _room(self.register, self.member, c.class_id)
        check_moment(self.register.days(), room.section_code, c.day, c.moment, self.today, self.member.access(room))
        marks = marks_of(c.moment, c.shown, c.absent, c.late, {p["student_id"] for p in self.register.pupils(room.id)})
        roll_id = self.register.keep(room.id, c.day, c.moment, marks, c.taken_at)
        if roll_id is None:
            by = (self.register.roll(room.id, c.day, c.moment) or {}).get("taken_by") or "une autre personne"
            raise AlreadyCalled(f"L’appel de {room.label} est déjà fait par {by}. Ouvrez-le pour corriger un élève.")
        counts = {s: sum(1 for v in marks.values() if v == s) for s in ("PRESENT", "ABSENT", "LATE")}
        self.trail.record("ATTENDANCE_CALL_MADE", "AttendanceRoll", roll_id, {"class": room.label, "day": c.day, "moment": c.moment, **counts})
        return {"id": roll_id, "class_id": room.id, "day": c.day.isoformat(), "moment": c.moment,
                "present": counts["PRESENT"], "absent": counts["ABSENT"], "late": counts["LATE"]}

    def correct(self, c: CorrectCall) -> dict[str, Any]:
        room = _room(self.register, self.member, c.class_id)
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
