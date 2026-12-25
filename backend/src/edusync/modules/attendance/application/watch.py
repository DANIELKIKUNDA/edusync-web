"""« Élèves à suivre »: who misses school, why the school should act, and the contact with the family."""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from typing import Any
from uuid import UUID

from edusync.modules.attendance.application.rights import Member
from edusync.modules.attendance.domain.family_letter import write
from edusync.modules.attendance.domain.watch import HOW, Day, Watched, check_contact, look, say, to_contact, urgency
from edusync.modules.attendance.ports.register import ClassRoom, Register, Trail
from edusync.modules.attendance.ports.watch import Called, Contact, Family, WatchDesk


@dataclass(slots=True)
class WatchQueries:
    register: Register
    desk: WatchDesk
    member: Member
    today: date
    portal: bool = False                 # the school has the parents' application

    def pupils(self) -> dict[str, Any]:
        rooms = {r.id: r for r in self.register.classes(self.today) if self.member.access(r).may_see}
        found = self._watched(list(rooms))
        ids = [p.student_id for p, _ in found]
        contacts = self.desk.contacts(ids)
        told = self.desk.told(ids) if self.portal else {}
        writes = {i for i, r in rooms.items() if self.member.may_write(r)}
        families = self.desk.families([p.student_id for p, _ in found if p.class_id in writes])      # no phone for whoever writes to nobody
        school = self.desk.school() if any(p.class_id in writes for p, _ in found) else None
        items = []
        for p, w in sorted(found, key=lambda x: (urgency(x[1]), x[0].name)):
            room, seen, family = rooms[p.class_id], contacts.get(p.student_id), families.get(p.student_id)
            items.append({"student_id": p.student_id, "name": p.name, "class_id": p.class_id, "class_label": room.label, "signs": [{"code": s.code, "text": say(s)} for s in w.signs],
                          "to_contact": to_contact(w, seen.on if seen else None), "contact": _contact(seen), "may_contact": p.class_id in writes,
                          "told_on": told[p.student_id].isoformat() if p.student_id in told else None,
                          "justify": {"from": w.to_justify[0].isoformat(), "to": w.to_justify[1].isoformat()} if w.to_justify and self.member.access(room).may_call else None,
                          "family": self._family(family), "message": write(school, today=self.today, addressee=family.name if family else "", child=p.name,
                                                                           class_label=room.label, watched=w) if school and p.class_id in writes else None})
        return {"today": self.today.isoformat(), "items": items}

    def _watched(self, class_ids: list[str]) -> list[tuple[Called, Watched]]:
        days = self.register.days()
        called = self.desk.called(class_ids) if class_ids else []
        spans: dict[str, list[tuple[date, date, str]]] = defaultdict(list)
        for student, a, b, reason in self.desk.excuses([p.student_id for p in called]) if called else []:
            spans[student].append((a, b, reason))
        out = []
        for p in called:
            history = [Day(d, absent, late, next((r for a, b, r in spans[p.student_id] if a <= d <= b), None) if absent else None)
                       for d, absent, late in p.days if d <= self.today and days.closed(d) is None]
            if w := look(history, self.today):
                out.append((p, w))
        return out

    def _family(self, f: Family | None) -> dict[str, Any] | None:
        return {"name": f.name, "phone": f.phone, "portal": self.portal and f.on_portal} if f else None


def _contact(c: Contact | None) -> dict[str, Any] | None:
    return {"on": c.on.isoformat(), "how": HOW.get(c.how, c.how), "note": c.note, "by": c.by} if c else None


@dataclass(frozen=True, slots=True)
class NoteContact:
    class_id: UUID
    student_id: UUID
    how: str
    note: str = ""


@dataclass(slots=True)
class ContactHandler:
    register: Register
    desk: WatchDesk
    trail: Trail
    member: Member
    today: date

    def note(self, c: NoteContact) -> dict[str, Any]:
        note = check_contact(c.how, c.note)
        room = self._room(str(c.class_id))
        student = str(c.student_id)
        if student not in {p.student_id for p in self.register.members(room.id) if p.present_on_list(self.today)}:
            raise LookupError("Élève introuvable dans cette classe")
        kept = self.desk.keep(student, self.today, c.how, note)
        self.trail.record("ATTENDANCE_FAMILY_CONTACTED", "AttendanceContact", kept, {"student_id": student, "class": room.label, "how": c.how})
        return {"id": kept, "student_id": student}

    def _room(self, class_id: str) -> ClassRoom:
        room = next((r for r in self.register.classes(self.today) if r.id == class_id and self.member.access(r).may_see), None)
        if room is None:
            raise LookupError("Classe introuvable dans votre périmètre")
        if not self.member.may_write(room):
            raise PermissionError("La direction contacte les familles.")
        return room
