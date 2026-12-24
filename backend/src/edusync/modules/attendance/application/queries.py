"""What the screens read: the calls of a day, one class, the report of a day or a week, the register of a month."""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any
from uuid import UUID

from edusync.modules.attendance.application.rights import CONFIGURE, READ, Member
from edusync.modules.attendance.domain.absence import reason_text
from edusync.modules.attendance.domain.averages import Tally, together
from edusync.modules.attendance.domain.roll import ABSENT, LATE, PRESENT, TITULAR_DAYS_BACK
from edusync.modules.attendance.domain.roster import Pupil, counted_marks, month_tally
from edusync.modules.attendance.domain.school_days import MAY_CALL_TWICE, SchoolDays
from edusync.modules.attendance.ports.register import ClassRoom, Register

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
        tallies = _by_roll(self.register.marks([x["id"] for x in rolls]))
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
        pupils = [{"student_id": p.student_id, "name": p.name, "gender": p.gender} for p in self.register.members(r.id) if p.present_on_list(day)]
        here = {p["student_id"] for p in pupils}
        gone = [{"student_id": s, "name": n, "gender": None, "left": True} for s, n in sorted(names.items(), key=lambda x: x[1]) if s not in here]
        access = self.member.access(r)
        excused = {}
        for e in self.register.excuses(day, day, [p["student_id"] for p in pupils + gone]):
            excused.setdefault(e["student_id"], {"id": e["id"], "reason": reason_text(e["reason"], e["note"]), "until": e["ends_on"].isoformat()})
        return {"class": {"id": r.id, "label": r.label, "titular": r.titular_name}, "day": day.isoformat(), "today": self.today.isoformat(),
                "closed": days.closed(day), "back_on": _iso(days.next_open(day)) if days.closed(day) else None, "calendar": self._calendar(days),
                "moments": list(days.moments(r.section_code)), "may_call": access.may_call,
                "too_late": not access.directs and (self.today - day).days > TITULAR_DAYS_BACK, "pupils": pupils + gone, "excused": excused,
                "calls": {k: {"by": x["taken_by"], "at": x["taken_at"], "marks": marks[x["id"]]} for k, x in rolls.items()}}

    # ------------------------------------------------------------------------------------------------ report of the direction
    def report(self, since: date, until: date) -> dict[str, Any]:
        """Who was absent, who was late, class by class, with the rates. The worst class first."""
        days, rooms = self.register.days(), self._rooms(self.today)
        rolls = [x for x in self.register.rolls(since, until, [r.id for r in rooms]) if days.closed(x["day"]) is None]
        of_roll = {x["id"]: x for x in rolls}
        tallies: dict[str, Tally] = defaultdict(Tally)
        people: dict[str, dict[str, dict]] = defaultdict(dict)
        for x in rolls:
            tallies[x["class_id"]].rolls += 1
        for m in self.register.marks(list(of_roll)):
            x = of_roll[m["roll_id"]]
            tallies[x["class_id"]].add(m["status"])
            if m["status"] in (ABSENT, LATE):
                p = people[x["class_id"]].setdefault(m["student_id"], {"student_id": m["student_id"], "name": m["name"], "absent_days": set(), "late_days": set(), "left_early": set()})
                key = "late_days" if m["status"] == LATE else "absent_days" if x["moment"] == "ENTRY" else "left_early"
                p[key].add(x["day"].isoformat())
        excuses = self._excuses(since, until, [s for group in people.values() for s in group])
        school_days = [d for d in _days(since, min(until, self.today)) if days.closed(d) is None]
        out = []
        for r in rooms:
            if not r.pupils and r.id not in tallies:
                continue
            seen = [{**p, "absent_days": sorted(p["absent_days"]), "late_days": sorted(p["late_days"]), "left_early": sorted(p["left_early"] - p["absent_days"]),
                     "justified": {d: excuses[p["student_id"], d] for d in sorted(p["absent_days"] | p["left_early"]) if (p["student_id"], d) in excuses}}
                    for p in people.get(r.id, {}).values()]
            wanted = len(school_days) * len(days.moments(r.section_code))
            out.append({"class_id": r.id, "label": r.label, "section_label": r.section_label, "titular": r.titular_name, **tallies[r.id].figures(),
                        "missing_calls": max(0, wanted - tallies[r.id].rolls), "may_justify": self.member.access(r).may_call,
                        "unjustified": sum(len(set(p["absent_days"]) | set(p["left_early"])) - len(p["justified"]) for p in seen), "pupils": sorted(seen, key=lambda p: p["name"])})
        out.sort(key=lambda c: (-(c["absence_rate"] or 0), -(c["late_rate"] or 0)))
        return {"since": since.isoformat(), "until": until.isoformat(), "today": self.today.isoformat(), "school_days": len(school_days),
                "closed": days.closed(since) if since == until else None, "summary": {**together(tallies.values()).figures(), "missing_calls": sum(c["missing_calls"] for c in out),
                                                                                   "unjustified": sum(c["unjustified"] for c in out)}, "classes": out}

    # ------------------------------------------------------------------------------------------------ the register of a month
    def month(self, class_id: UUID, year: int, month: int) -> dict[str, Any]:
        """The register: the pupils of that month, their marks, and the average of the month and since the start of the year."""
        r, days = self._room(class_id, self.today), self.register.days()
        first, last = _month_of(date(year, month, 1))
        calls = sorted((x for x in self.register.rolls(days.year_start, days.year_end, [r.id]) if days.closed(x["day"]) is None), key=lambda x: (x["day"], x["moment"]))
        rolls = [x for x in calls if first <= x["day"] <= last]
        members = self.register.members(r.id)
        cells: dict[str, dict[str, str]] = defaultdict(dict)
        for m in self.register.marks([x["id"] for x in rolls]):
            cells[m["student_id"]][m["roll_id"]] = m["status"]
        excuses = self._excuses(first, last, list(cells))
        movers = self._movers(r.id, members)
        lines, before = [], 0
        for p in members:
            line = p.line(first, last)
            if line is None:
                continue
            marks = [_shown(cells[p.student_id].get(x["id"]) if line.left is None or x["day"] < line.left else None,
                            (p.student_id, x["day"].isoformat()) in excuses) for x in rolls]
            present, late = sum(1 for m in marks if m in (PRESENT, LATE)), marks.count(LATE)
            if line.counted and p.student_id in movers:
                counted = counted_marks(p, [(x["day"], x["moment"]) for x in rolls], *movers[p.student_id])
                present, late = len(counted) - counted.count(ABSENT), counted.count(LATE)
            elif line.counted and line.arrived:
                before += sum(1 for x in rolls if x["day"] < line.arrived)
            lines.append({"student_id": p.student_id, "name": p.name, "marks": marks, "arrived": _iso(line.arrived),
                          "from_class": bool(line.arrived) and any(s.end == line.arrived for s in p.elsewhere),
                          "left": {"day": line.left.isoformat(), "why": line.why} if line.left else None,
                          **(month_tally(len(rolls), [(present, late)]) if line.counted else Tally()).figures()})
        current, since_start, so_far, rows = f"{year:04d}-{month:02d}", Tally(), Tally(), []
        for k, tally in self._months(members, calls, movers):
            so_far = so_far.plus(tally)
            rows.append({"month": k, **tally.figures(), "since_start": so_far.figures()})
            if k <= current:
                since_start = so_far
        open_days = [d for d in _days(first, min(last, self.today)) if days.closed(d) is None]
        return {"class": {"id": r.id, "label": r.label, "titular": r.titular_name}, "month": current, "today": self.today.isoformat(),
                "columns": [{"day": x["day"].isoformat(), "moment": x["moment"]} for x in rolls], "pupils": lines,
                "figures": next((x for x in rows if x["month"] == current), Tally().figures()), "since_start": since_start.figures(),
                "before_arrival": before, "not_counted": sum(1 for p in lines if p["left"]),
                "twice": len(days.moments(r.section_code)) > 1, "missing_calls": max(0, len(open_days) * len(days.moments(r.section_code)) - len(rolls)),
                "months": rows, "year": so_far.figures()}

    def _movers(self, class_id: str, members: list[Pupil]) -> dict[str, tuple[dict, dict]]:
        """The marks of the pupils who changed class: those of this class, and those of the others."""
        out: dict[str, tuple[dict, dict]] = {p.student_id: ({}, {}) for p in members if p.elsewhere}
        for m in self.register.marks_of(list(out)):
            out[m["student_id"]][0 if m["class_id"] == class_id else 1][(m["day"], m["moment"])] = m["status"]
        return out

    def _months(self, members: list[Pupil], calls: list[dict], movers: dict[str, tuple[dict, dict]]) -> list[tuple[str, Tally]]:
        """Each month on its own list of pupils."""
        per_month: dict[str, list] = defaultdict(list)
        for x in calls:
            per_month[x["day"].strftime("%Y-%m")].append((x["day"], x["moment"]))
        seen = {(m["month"], m["student_id"]): (m["present"], m["late"]) for m in self.register.presences([x["id"] for x in calls])}
        for p in (p for p in members if p.student_id in movers):
            for k, of_month in per_month.items():
                counted = counted_marks(p, of_month, *movers[p.student_id])
                seen[(k, p.student_id)] = (len(counted) - counted.count(ABSENT), counted.count(LATE))
        out = []
        for k in sorted(per_month):
            first, last = _month_of(date(int(k[:4]), int(k[5:]), 1))
            counted = [p for p in members if (line := p.line(first, last)) and line.counted]
            out.append((k, month_tally(len(per_month[k]), (seen.get((k, p.student_id), (0, 0)) for p in counted))))
        return out

    def settings(self) -> dict[str, Any]:
        days = self.register.days()
        return {"saturday": days.saturday, "twice": sorted(days.twice), "may_twice": list(MAY_CALL_TWICE), "days_off": self.register.days_off(),
                "year_start": days.year_start.isoformat(), "year_end": days.year_end.isoformat(),
                "holidays_to_add": [{"label": d.label, "day": d.starts_on.isoformat()} for d in days.missing_holidays()],
                "may_configure": CONFIGURE in self.member.permissions}

    # ------------------------------------------------------------------------------------------------ helpers
    def _rooms(self, day: date) -> list[ClassRoom]:
        return sorted((r for r in self.register.classes(day) if self.member.access(r).may_see), key=lambda r: not r.mine)

    def _room(self, class_id: UUID, day: date) -> ClassRoom:
        room = next((r for r in self._rooms(day) if r.id == str(class_id)), None)
        if room is None:
            raise LookupError("Classe introuvable dans votre périmètre")
        return room

    def _excuses(self, since: date, until: date, student_ids: list[str]) -> dict[tuple[str, str], str]:
        """(pupil, day) → the reason; the latest one noted wins."""
        out: dict[tuple[str, str], str] = {}
        for e in self.register.excuses(since, until, student_ids):
            for d in _days(max(since, e["starts_on"]), min(until, e["ends_on"])):
                out.setdefault((e["student_id"], d.isoformat()), reason_text(e["reason"], e["note"]))
        return out

    def callers(self) -> list[dict[str, Any]]:
        if not any(self.member.may_entrust(r) for r in self._rooms(self.today)):
            raise PermissionError("La direction choisit qui remplace le titulaire.")
        return self.register.callers()

    def _calendar(self, days: SchoolDays) -> dict[str, str | None]:
        return {d.isoformat(): days.closed(d) for d in _days(self.today, self.today + timedelta(days=DAYS_AHEAD))}


def _cover(r: ClassRoom) -> dict[str, Any] | None:
    c = r.cover
    return {"id": c.id, "name": c.name, "mine": c.mine, "until": c.ends_on.isoformat()} if c else None


def _shown(mark: str | None, excused: bool) -> str | None:
    """In the register a justified absence reads differently; the averages do not change."""
    return "JUSTIFIED" if mark == ABSENT and excused else mark


def _by_roll(marks: list[dict]) -> dict[str, Tally]:
    out: dict[str, Tally] = defaultdict(lambda: Tally(rolls=1))
    for m in marks:
        out[m["roll_id"]].add(m["status"])
    return out


def _days(since: date, until: date) -> list[date]:
    return [since + timedelta(days=i) for i in range((until - since).days + 1)]


def _month_of(first: date) -> tuple[date, date]:
    return first, (first + timedelta(days=31)).replace(day=1) - timedelta(days=1)


def _iso(day: date | None) -> str | None:
    return day.isoformat() if day else None
