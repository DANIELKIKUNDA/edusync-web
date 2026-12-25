"""What the screens read: the calls of a day, one class, the report of a day or a week, the register of a month."""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any
from uuid import UUID

from edusync.modules.attendance.domain.absence import Justified, reason_text, reasons_by_day
from edusync.modules.attendance.domain.averages import Tally, tally_by_roll, together
from edusync.modules.attendance.domain.classroom import ClassRoom
from edusync.modules.attendance.domain.month_register import PupilLine, lines_of, months_of, moves_of, since_start
from edusync.modules.attendance.domain.report import ClassReport, Missing, by_class, check_span
from edusync.modules.attendance.domain.rights import CONFIGURE, READ, Member
from edusync.modules.attendance.domain.roll import Mark, Roll, too_late
from edusync.modules.attendance.domain.roster import on_list
from edusync.modules.attendance.domain.school_days import MAY_CALL_TWICE, SchoolDays, days_between, month_of
from edusync.modules.attendance.ports.register import Register

DAYS_AHEAD = 21              # days a phone knows in advance, to open the right call without network


@dataclass(slots=True)
class AttendanceQueries:
    register: Register
    member: Member
    today: date

    # ------------------------------------------------------------------------------------------------ the calls of a day
    def day(self, day: date) -> dict[str, Any]:
        days, rooms = self.register.days(), self._rooms(day)
        done: dict[str, dict] = defaultdict(dict)
        rolls = self.register.rolls(day, day, [r.id for r in rooms])
        tallies = tally_by_roll([x["id"] for x in rolls], self._marks([x["id"] for x in rolls]))
        for x in rolls:
            t = tallies[x["id"]]
            done[x["class_id"]][x["moment"]] = {"absent": t.absent, "late": t.late, "called": t.called, "by": x["taken_by"], "at": x["taken_at"]}
        closed = days.closed(day)
        items = [{"class_id": r.id, "label": r.label, "section_label": r.section_label, "titular": r.titular_name, "mine": r.mine, "pupils": r.pupils,
                  "may_call": self.member.access(r).may_call, "may_entrust": self.member.may_entrust(r), "cover": _cover(r), "moments": list(days.moments(r.section_code)), "calls": done.get(r.id, {})} for r in rooms if r.pupils]
        wanted = [(i, m) for i in items for m in i["moments"]] if closed is None else []
        total = together(tallies.values()) if closed is None else Tally()
        return {"day": day.isoformat(), "today": self.today.isoformat(), "closed": closed, "back_on": _iso(days.next_open(day)) if closed else None,
                "calendar": self._calendar(days), "follows": READ in self.member.permissions, "may_configure": CONFIGURE in self.member.permissions, "classes": items,
                "summary": {**total.figures(), "wanted": len(wanted), "done": sum(1 for i, m in wanted if m in i["calls"])}}

    def room(self, class_id: UUID, day: date) -> dict[str, Any]:
        r, days = self._room(class_id, day), self.register.days()
        rolls = {x["moment"]: x for x in self.register.rolls(day, day, [r.id])}
        marks: dict[str, dict[str, str]] = defaultdict(dict)
        names: dict[str, str] = {}
        for m in self.register.marks([x["id"] for x in rolls.values()]):
            marks[m["roll_id"]][m["student_id"]] = m["status"]; names[m["student_id"]] = m["name"]
        pupils = [{"student_id": p.student_id, "name": p.name, "gender": p.gender} for p in on_list(self.register.members(r.id), day).values()]
        here = {p["student_id"] for p in pupils}
        gone = [{"student_id": s, "name": n, "gender": None, "left": True} for s, n in sorted(names.items(), key=lambda x: x[1]) if s not in here]
        access = self.member.access(r)
        excused = {}
        for e in self.register.excuses(day, day, [p["student_id"] for p in pupils + gone]):
            excused.setdefault(e["student_id"], {"id": e["id"], "reason": reason_text(e["reason"], e["note"]), "until": e["ends_on"].isoformat()})
        return {"class": {"id": r.id, "label": r.label, "titular": r.titular_name}, "day": day.isoformat(), "today": self.today.isoformat(),
                "closed": days.closed(day), "back_on": _iso(days.next_open(day)) if days.closed(day) else None, "calendar": self._calendar(days),
                "moments": list(days.moments(r.section_code)), "may_call": access.may_call,
                "too_late": too_late(access, day, self.today), "pupils": pupils + gone, "excused": excused,
                "calls": {k: {"by": x["taken_by"], "at": x["taken_at"], "marks": marks[x["id"]]} for k, x in rolls.items()}}

    # ------------------------------------------------------------------------------------------------ report of the direction
    def report(self, since: date, until: date) -> dict[str, Any]:
        """Who was absent, who was late, class by class, with the rates. The worst class first."""
        check_span(since, until)
        days, rooms = self.register.days(), self._rooms(self.today)
        rolls = [r for r in self._rolls(since, until, [r.id for r in rooms]) if days.closed(r.day) is None]
        reports = by_class(rolls, self._marks([r.id for r in rolls]))
        reasons = self._reasons(since, until, [p.student_id for x in reports.values() for p in x.pupils])
        for x in reports.values():
            for p in x.pupils:
                p.justify(reasons)
        last = min(until, self.today)
        shown = sorted(((r, reports.get(r.id) or ClassReport()) for r in rooms if r.pupils or r.id in reports), key=lambda x: x[1].worst_first())
        classes = [{"class_id": r.id, "label": r.label, "section_label": r.section_label, "titular": r.titular_name, **x.tally.figures(),
                    "missing_calls": days.missing_calls(r.section_code, since, last, x.tally.rolls), "may_justify": self.member.access(r).may_call,
                    "unjustified": x.unjustified, "pupils": [_missing(p) for p in x.pupils]} for r, x in shown]
        return {"since": since.isoformat(), "until": until.isoformat(), "today": self.today.isoformat(), "school_days": len(days.open_days(since, last)),
                "closed": days.closed(since) if since == until else None, "classes": classes,
                "summary": {**together(x.tally for x in reports.values()).figures(), "missing_calls": sum(c["missing_calls"] for c in classes),
                            "unjustified": sum(c["unjustified"] for c in classes)}}

    # ------------------------------------------------------------------------------------------------ the register of a month
    def month(self, class_id: UUID, year: int, month: int) -> dict[str, Any]:
        """The register: the pupils of that month, their marks, and the average of the month and since the start of the year."""
        room, days = self._room(class_id, self.today), self.register.days()
        first, last = month_of(date(year, month, 1))
        calls = sorted((r for r in self._rolls(days.year_start, days.year_end, [room.id]) if days.closed(r.day) is None), key=lambda r: (r.day, r.moment))
        rolls = [r for r in calls if first <= r.day <= last]
        members = self.register.members(room.id)
        marks = {(m.student_id, m.roll_id): m.status for m in self._marks([r.id for r in rolls])}
        moves = moves_of(members, room.id, ((m["student_id"], m["class_id"], (m["day"], m["moment"]), m["status"])
                                            for m in self.register.marks_of([p.student_id for p in members if p.elsewhere])))
        lines = lines_of(members, rolls, marks, self._reasons(first, last, sorted({s for s, _ in marks})), moves, first, last)
        presences = {(m["month"], m["student_id"]): (m["present"], m["late"]) for m in self.register.presences([r.id for r in calls])}
        rows, current = months_of(members, calls, presences, moves), f"{year:04d}-{month:02d}"
        return {"class": {"id": room.id, "label": room.label, "titular": room.titular_name}, "month": current, "today": self.today.isoformat(),
                "columns": [{"day": r.day.isoformat(), "moment": r.moment} for r in rolls], "pupils": [_line(x) for x in lines],
                "figures": next(({"month": x.month, **x.tally.figures(), "since_start": x.since_start.figures()} for x in rows if x.month == current), Tally().figures()),
                "since_start": since_start(rows, current).figures(), "before_arrival": sum(x.before_arrival for x in lines),
                "not_counted": sum(1 for x in lines if not x.line.counted), "twice": len(days.moments(room.section_code)) > 1,
                "missing_calls": days.missing_calls(room.section_code, first, min(last, self.today), len(rolls)),
                "months": [{"month": x.month, **x.tally.figures(), "since_start": x.since_start.figures()} for x in rows],
                "year": (rows[-1].since_start if rows else Tally()).figures()}

    def settings(self) -> dict[str, Any]:
        days = self.register.days()
        return {"saturday": days.saturday, "twice": sorted(days.twice), "may_twice": list(MAY_CALL_TWICE), "days_off": self.register.days_off(),
                "year_start": days.year_start.isoformat(), "year_end": days.year_end.isoformat(),
                "holidays_to_add": [{"label": d.label, "day": d.starts_on.isoformat()} for d in days.missing_holidays()],
                "may_configure": CONFIGURE in self.member.permissions}

    # ------------------------------------------------------------------------------------------------ helpers
    def _rooms(self, day: date) -> list[ClassRoom]:
        return self.member.visible(self.register.classes(day))

    def _room(self, class_id: UUID, day: date) -> ClassRoom:
        return self.member.room(self.register.classes(day), str(class_id))

    def _rolls(self, since: date, until: date, class_ids: list[str]) -> list[Roll]:
        return [Roll(x["id"], x["class_id"], x["day"], x["moment"]) for x in self.register.rolls(since, until, class_ids)]

    def _marks(self, roll_ids: list[str]) -> list[Mark]:
        return [Mark(m["roll_id"], m["student_id"], m["name"], m["status"]) for m in self.register.marks(roll_ids)]

    def _reasons(self, since: date, until: date, student_ids: list[str]) -> dict[tuple[str, date], str]:
        return reasons_by_day((Justified(e["student_id"], e["starts_on"], e["ends_on"], reason_text(e["reason"], e["note"]))
                               for e in self.register.excuses(since, until, student_ids)), since, until)

    def callers(self) -> list[dict[str, Any]]:
        self.member.check_entrust(self._rooms(self.today))
        return self.register.callers()

    def _calendar(self, days: SchoolDays) -> dict[str, str | None]:
        return {d.isoformat(): days.closed(d) for d in days_between(self.today, self.today + timedelta(days=DAYS_AHEAD))}


def _cover(r: ClassRoom) -> dict[str, Any] | None:
    c = r.cover
    return {"id": c.id, "name": c.name, "mine": c.mine, "until": c.ends_on.isoformat()} if c else None


def _missing(p: Missing) -> dict[str, Any]:
    return {"student_id": p.student_id, "name": p.name, "absent_days": _isos(p.absent), "late_days": _isos(p.late), "left_early": _isos(p.left_early),
            "justified": {d.isoformat(): reason for d, reason in p.justified.items()}}


def _line(x: PupilLine) -> dict[str, Any]:
    return {"student_id": x.pupil.student_id, "name": x.pupil.name, "marks": x.marks, "arrived": _iso(x.line.arrived), "from_class": x.from_class,
            "left": {"day": x.line.left.isoformat(), "why": x.line.why} if x.line.left else None, **x.tally.figures()}


def _isos(days: set[date]) -> list[str]:
    return [d.isoformat() for d in sorted(days)]


def _iso(day: date | None) -> str | None:
    return day.isoformat() if day else None
