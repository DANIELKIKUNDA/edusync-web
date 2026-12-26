"""The assistant that warns by itself (V2 lot 4g, owner 2026-11-26: « mon système doit être comme un agent IA »; « il ne faut
pas donner le travail au chef »). It looks at every class of the active year and tells the right person the one thing to do."""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from typing import Any

from edusync.modules.pedagogy.application.class_results import ClassSheetQueries, PeriodQueries
from edusync.modules.pedagogy.domain import assistant as rules
from edusync.modules.pedagogy.ports.reminders import AssistantReader, PedagogyBell


@dataclass(slots=True)
class AssistantHandler:
    reader: AssistantReader
    sheets: ClassSheetQueries
    periods: PeriodQueries
    bell: PedagogyBell

    def run(self, today: date) -> int:
        """One pass for one school. Returns the number of notifications written."""
        year = self.reader.active_year()
        if year is None:
            return 0
        states = {s: self.periods.states(year["id"], s, today=date.today()) for s in ("TRIMESTRIEL", "SEMESTRIEL")}
        views = [v for row in self.reader.classes(year["id"]) if (v := self._view(row, year, states))]
        notes = rules.notice(views, teachers=self.reader.teachers(), proclaimed=self.reader.proclaimed(year["id"]), today=today)
        sent = sum(self.bell.tell(user, title, body, not_again_within_days=rules.NEVER_TWICE_WITHIN) for user, title, body in notes.messages())
        for (code, label), lines in notes.sections.items():
            sent += self.bell.tell_direction(code, f"{label} : résultats pas encore proclamés", "\n".join(lines[:15]), right=rules.DIRECTION, key=f"{code}:{today.isoformat()}")
        return sent

    def _view(self, row: Mapping[str, Any], year: Mapping[str, Any], states: Mapping[str, dict]) -> rules.ClassView | None:
        structure = row["structure"] or "SEMESTRIEL"
        if not states.get(structure):
            return None
        sheet = self.sheets.sheet(year, row["id"])
        if not sheet["lines"]:
            return None
        if not rules.periods_done(states[structure]):
            return rules.ClassView(row, structure, states[structure], sheet)
        reader = self.sheets.reader
        return rules.ClassView(row, structure, states[structure], sheet, reader.arrivals(row["id"], year["id"]), frozenset(reader.caught_up(row["id"], year["id"])))
