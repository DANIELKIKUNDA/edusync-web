"""The sheet of a class and the state of its periods — no permission check here: the caller has done it."""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from typing import Any
from uuid import UUID

from edusync.modules.pedagogy.domain import calendar as cal
from edusync.modules.pedagogy.domain.class_sheet import class_sheet, empty_sheet
from edusync.modules.pedagogy.ports.results import CalendarReader, ClassReader
from edusync.shared.application.errors import NotFound


@dataclass(slots=True)
class ClassSheetQueries:
    reader: ClassReader

    def sheet(self, year: Mapping[str, Any], class_id: UUID, membership_id: UUID | None = None) -> dict[str, Any]:
        found = self.reader.class_(class_id, year["id"], membership_id)
        if found is None:
            raise NotFound("Classe introuvable")
        if not found["programme_id"]:
            return empty_sheet(year, found)
        return class_sheet(year, found, self.reader.programme(found["programme_id"]), self.reader.pupils(class_id, year["id"]), self.reader.marks(class_id, year["id"]))


@dataclass(slots=True)
class PeriodQueries:
    reader: CalendarReader

    def states(self, year_id: UUID, structure: str, today: date) -> dict[str, dict[str, Any]]:
        """Entry state of every period of a SAVED calendar (lot 3b: grades and conduct follow it). Empty when the school
        has not saved this calendar yet — nothing may then be entered."""
        found = self.reader.periods(year_id, structure)
        if found is None:
            return {}
        validated, periods = found
        out = {}
        for p in periods:
            closed = p["entry_closed_at"] is not None
            state = cal.entry_state(cal.Period(p["code"], p["starts_on"], p["ends_on"]), validated=validated, closed=closed, today=today)
            out[p["code"]] = {"code": p["code"], "label": cal.label(structure, p["code"]), "sort_order": p["sort_order"], "starts_on": p["starts_on"],
                              "ends_on": p["ends_on"], "state": state, "allowed": cal.entry_allowed(state), "closed": closed}
        return out
