"""What each school still has to finish, and its pupils in danger: reading side only. The rules are in the domain."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Any

from edusync.modules.organisations.domain.members import OrganisationActor
from edusync.modules.organisations.domain.policy import HEADCOUNTS
from edusync.modules.organisations.domain.work import WHY_NO_WORK, Danger, Task, WorkLine, all_danger, lines
from edusync.modules.organisations.ports.reading import Portfolio, SchoolWorks


def _task(t: Task) -> dict[str, Any]:
    return {"code": t.code, "label": t.label, "done": t.done, "total": t.total, "left": t.left, "share": t.share}


def _danger(d: Danger | None) -> dict[str, Any] | None:
    return {"pupils": d.pupils, "both": d.both, "absent": d.absent, "failing": d.failing, "share": d.share} if d else None


def _line(x: WorkLine) -> dict[str, Any]:
    return {"id": str(x.school.id), "name": x.school.name, "last_use": x.school.last_use.isoformat() if x.school.last_use else None, "to_finish": x.to_finish, "tasks": [_task(t) for t in x.tasks],
            "danger": _danger(x.danger)}


@dataclass(slots=True)
class WorkQueries:
    portfolio: Portfolio
    works: SchoolWorks
    actor: OrganisationActor
    today: date

    def whole(self) -> dict[str, Any]:
        self.actor.require(HEADCOUNTS)
        schools = list(self.portfolio.schools(self.actor.organisation_id))
        read = self.works.of(schools, self.today)
        found = lines([(w, self.actor.sees_at(s["modules"])) for s, w in zip(schools, read)], self.today)
        return {"organisation": self.actor.organisation_name, "on": self.today.isoformat(), "schools": len(schools), "up_to_date": sum(1 for x in found if not x.to_finish), "danger": _danger(all_danger(found)),
                "by_school": [_line(x) for x in found], "missing": [{"id": str(w.id), "name": w.name, "why": WHY_NO_WORK[w.state]} for w in read if w.state in WHY_NO_WORK]}
