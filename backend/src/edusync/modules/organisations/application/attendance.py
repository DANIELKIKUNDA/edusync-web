"""The calls of an organisation, reading side only: the whole, then one school. The rules are in the domain."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Any
from uuid import UUID

from edusync.modules.organisations.domain.attendance import NO_PEDAGOGY, WHY_NO_CALLS, Attendance, CallLine, Month, SchoolCalls, months_since
from edusync.modules.organisations.domain.members import OrganisationActor
from edusync.modules.organisations.domain.policy import ATTENDANCE
from edusync.modules.organisations.ports.reading import Portfolio, Row, SchoolRollCalls
from edusync.shared.application.errors import NotFound


def _line(x: CallLine) -> dict[str, Any]:
    return {"code": x.code, "label": x.label, "called": x.tally.called, "absent": x.tally.absent, "late": x.tally.late, "absence_rate": x.absence_rate, "late_rate": x.late_rate,
            "calls": x.tally.rolls, "expected": x.expected, "missing_calls": x.missing, "unjustified": x.unjustified, "alarming": x.alarming, "detail": [_line(d) for d in x.detail]}


@dataclass(slots=True)
class AttendanceFigures:
    portfolio: Portfolio
    calls: SchoolRollCalls
    actor: OrganisationActor
    today: date

    def whole(self, month: str | None) -> dict[str, Any]:
        self.actor.require(ATTENDANCE)
        chosen, schools = Month.of(month, self.today), list(self.portfolio.schools(self.actor.organisation_id))
        read = self._read(schools, chosen)
        return {**self._shown(read, chosen), "schools": len(schools), "by_school": [_line(x) for x in read.by_school()],
                "missing": [{"id": str(s.id), "name": s.name, "why": WHY_NO_CALLS[s.state]} for s in read.missing]}

    def school(self, school_id: UUID, month: str | None) -> dict[str, Any]:
        self.actor.require(ATTENDANCE)
        chosen, found = Month.of(month, self.today), self.portfolio.school(self.actor.organisation_id, school_id)
        if found is None:
            raise NotFound("École introuvable dans votre organisation")
        self.actor.require_at(ATTENDANCE, found["modules"])
        read = self._read([found], chosen)
        return {**self._shown(read, chosen), "school": {"id": str(found["id"]), "name": found["name"]}, "missing": next((WHY_NO_CALLS[s.state] for s in read.missing), None),
                "classes": [_line(x) for x in read.by_class()]}

    def _read(self, schools: list[Row], month: Month) -> Attendance:
        """A school without the pédagogie is not even asked."""
        open_ = [s for s in schools if ATTENDANCE in self.actor.sees_at(s["modules"])]
        read = {c.id: c for c in self.calls.of(open_, month)}
        return Attendance(tuple(read.get(s["id"]) or SchoolCalls(s["id"], s["name"], NO_PEDAGOGY) for s in schools))

    def _shown(self, read: Attendance, month: Month) -> dict[str, Any]:
        return {"organisation": self.actor.organisation_name, "month": month.code, "until": month.last.isoformat(), "months": months_since(read.year_starts, self.today) or [month.code],
                "total": _line(read.total), "by_section": [_line(x) for x in read.by_section()], "by_level": [_line(x) for x in read.by_level()]}
