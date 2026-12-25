"""The conduct facts that come from the roll call: computed while a period is open, written once when it closes."""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from typing import Any

from edusync.modules.attendance.domain.conduct import Fact, facts, span
from edusync.modules.attendance.ports.conduct import CallsForConduct, Price
from edusync.modules.pedagogy.domain.grades import conduct_period


@dataclass(slots=True)
class ConductFromCalls:
    calls: CallsForConduct
    periods: Mapping[str, dict[str, Any]]            # the saved calendar: code → starts_on, ends_on, sort_order, closed
    today: date

    def open_facts(self, class_id: str) -> list[dict[str, Any]]:
        """Facts of the periods still open, the latest first. A closed period has its own, written at its closure."""
        opened = {c for c, p in self.periods.items() if not p["closed"]}
        found = [{"student_id": f.student_id, "period": period, "code": price.code, "label": price.label, "points": price.points, "day": f.day}
                 for f, period, price in self._facts([class_id], opened)]
        return sorted(found, key=lambda f: f["day"], reverse=True)

    def freeze(self, structure: str, period: str) -> None:
        for f, code, price in self._facts(self.calls.classes_of(structure), {period}):
            self.calls.write(code, f, price)

    def reopen(self, structure: str, period: str) -> None:
        self.calls.withdraw(self.calls.classes_of(structure), period, "Période rouverte : la conduite suit de nouveau l’appel")

    def _facts(self, class_ids: list[str], wanted: set[str]) -> list[tuple[Fact, str, Price]]:
        scale = self.calls.scale()
        if not wanted or not self.periods or not scale:
            return []
        since, until = span((p["starts_on"] for p in self.periods.values()), (p["ends_on"] for p in self.periods.values()), self.today)
        missed = self.calls.missed(class_ids, since, until)
        if not missed:
            return []
        students = sorted({m.student_id for m in missed})
        rows = list(self.periods.values())
        out = []
        for f in facts(self.calls.days(), self.today, missed, self.calls.excused(students, since, until), self.calls.reported(students, since, until)):
            period = conduct_period(rows, f.day)
            if period in wanted and f.kind in scale:
                out.append((f, period, scale[f.kind]))
        return out
