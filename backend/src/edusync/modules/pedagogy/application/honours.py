"""The palmarès of ONE section and its best pupils, reading side only. The rules are in the domain; the rights are checked before."""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, replace
from datetime import date
from typing import Any
from uuid import UUID

from edusync.modules.pedagogy.domain import honours as hn
from edusync.modules.pedagogy.domain import results as rs
from edusync.modules.pedagogy.domain.proclamation import read_snapshot
from edusync.modules.pedagogy.ports.honours import HonoursReader, Names, Row
from edusync.shared.application.errors import NotFound
from edusync.shared.domain.errors import RuleViolation

STRUCTURE = "SEMESTRIEL"


@dataclass(slots=True)
class HonoursQueries:
    reader: HonoursReader
    names: Names
    year: Mapping[str, Any]
    today: date

    def sections(self, allowed: frozenset[str] | None) -> list[dict[str, Any]]:
        """`allowed`: None = every section of the school."""
        return [{"code": s["code"].upper(), "label": s["label"], "classes": s["classes"], "marked": not hn.without_marks(s["code"]), "columns": self._columns(s)}
                for s in self.reader.sections(self.year["id"]) if allowed is None or s["code"].upper() in allowed]

    def section(self, code: str, column: str) -> hn.Section:
        found = next((s for s in self.reader.sections(self.year["id"]) if s["code"].upper() == code), None)
        if found is None:
            raise NotFound("Cette section n’a aucune classe cette année")
        if column not in {c["code"] for c in self._columns(found)}:
            raise RuleViolation("Cette période n’existe pas dans cette section.", 422)
        structure = found["structure"] or STRUCTURE
        rolls, titulars, rows = self.reader.rolls(self.year["id"], code), self._titulars(), self.reader.classes(self.year["id"], code)
        if hn.without_marks(code):
            return hn.Section(code, found["label"], column, structure, tuple(hn.unmarked_class(str(c["id"]), c["label"], titulars.get(c["id"], ""), rolls.get(c["id"], []), hn.year_ends(self.year["end_date"], self.today)) for c in rows))
        lists = self.reader.lists(self.year["id"], column)
        decided = self.reader.decisions(self.year["id"]) if column == hn.YEAR else {}
        return hn.Section(code, found["label"], column, structure, tuple(replace(self._class(c, column, lists.get(c["id"]), decided.get(c["id"], {}), rolls.get(c["id"], []), titulars.get(c["id"], "")), level=c["level"]) for c in rows))

    def _titulars(self) -> dict[Any, str]:
        held = self.reader.titulars(self.year["id"])
        names = self.names.find(set(held.values()))
        return {class_id: names.get(user, "") for class_id, user in held.items()}

    def _columns(self, section: Row) -> list[dict[str, str]]:
        if hn.without_marks(section["code"]):
            return [{"code": hn.YEAR, "label": "Fin d’année"}]
        return [{"code": c, "label": rs.LABELS[c]} for c, _sources in rs.STRUCTURES[section["structure"] or STRUCTURE]]

    @staticmethod
    def _class(c: Row, column: str, proclaimed: Row | None, decided: dict[int, list[Row]], roll: list[Row], titular: str) -> hn.ClassRoll:
        group = hn.group_of(c["option"], c["cycle"])
        if proclaimed is None:
            state = hn.EMPTY if not roll else hn.NOT_PROCLAIMED if c["has_programme"] else hn.NO_PROGRAMME
            return hn.ClassRoll(str(c["id"]), c["label"], group, titular, state)
        read = read_snapshot(proclaimed["snapshot"])
        return hn.marked_class(str(c["id"]), c["label"], group, read.document.titular or titular, column, read.document.results, roll, decided.get(1, ()), decided.get(2, ()), read.day.isoformat())


def shown(section: hn.Section, year_label: str) -> dict[str, Any]:
    """What the screen reads: the same sums as the paper."""
    def line(x: hn.Laureate) -> dict[str, Any]:
        p = x.pupil
        return {"student_id": p.student_id, "place": x.place, "name": p.name, "sex": p.sex, "class": x.class_label, "percent": rs.show_percent(p.percent), "mention": p.mention}

    def counts(table: dict[str, dict[str, Any]]) -> dict[str, dict[str, Any]]:
        return {k: {**row, "percent": rs.show_percent(row["percent"])} for k, row in table.items()}
    return {"section": {"code": section.code, "label": section.label, "marked": section.marked}, "year": year_label, "column": {"code": section.column, "label": rs.LABELS[section.column]},
            "counts": counts(section.counts), "best": [line(x) for x in section.best()],
            "groups": [{"label": g, "best": [line(x) for x in found]} for g, found in section.best_by_group()],
            "classes": [{"id": c.id, "label": c.label, "titular": c.titular, "ready": c.state == hn.READY, "why": hn.WHY.get(c.state), "counts": counts(c.counts), "best": [line(x) for x in c.best()]}
                        for c in section.classes]}
