"""The results of an organisation, reading side only: the whole, then one school. The rules are in the domain; each school is read
with the very query of its own palmarès, so the two can never disagree."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Any
from uuid import UUID

from edusync.modules.organisations.domain.figures import UNREADABLE
from edusync.modules.organisations.domain.members import OrganisationActor
from edusync.modules.organisations.domain.policy import RESULTS
from edusync.modules.organisations.domain.schooling import NO_PEDAGOGY, NO_YEAR, READ, WHY_NO_RESULTS, Laureate, Offer, ResultLine, ResultSight, SchoolOffers, Schooling, SchoolSection, choices, column_label
from edusync.modules.organisations.ports.reading import Portfolio, Row, SchoolPalmares
from edusync.modules.pedagogy.application.honours import HonoursQueries
from edusync.modules.pedagogy.domain.results import show_percent
from edusync.modules.pedagogy.ports.honours import HonoursReader
from edusync.shared.application.errors import NotFound


class _NoNames:
    """The titulars are not shown here: their names are not asked."""
    def find(self, user_ids):
        return {}


def _line(x: ResultLine) -> dict[str, Any]:
    return {"code": x.code, "label": x.label, "schools": x.schools, "classes": x.classes, "waiting_classes": x.waiting_classes, "taking_part": x.taking_part, "passed": x.passed,
            "rate": None if x.rate is None else float(x.rate), "detail": [_line(d) for d in x.detail]}


def _laureate(x: Laureate) -> dict[str, Any]:
    p = x.pupil
    return {"student_id": p.student_id, "place": x.place, "name": p.name, "sex": p.sex, "school_id": str(x.school_id), "school": x.school, "class": x.class_label,
            "percent": show_percent(p.percent), "mention": p.mention}


@dataclass(slots=True)
class ResultQueries:
    portfolio: Portfolio
    palmares: SchoolPalmares
    actor: OrganisationActor
    today: date

    def whole(self, section: str | None, column: str | None) -> dict[str, Any]:
        sight, schools = ResultSight.of(self.actor), list(self.portfolio.schools(self.actor.organisation_id))
        seen, read = self._read(schools, section, column)
        return {**self._shown(seen, read, sight), "schools": len(schools), "by_school": [_line(x) for x in read.by_school()],
                "missing": [{"id": str(s.id), "name": s.name, "why": WHY_NO_RESULTS[s.state]} for s in read.missing]}

    def school(self, school_id: UUID, section: str | None, column: str | None) -> dict[str, Any]:
        sight, found = ResultSight.of(self.actor), self.portfolio.school(self.actor.organisation_id, school_id)
        if found is None:
            raise NotFound("École introuvable dans votre organisation")
        self.actor.require_at(RESULTS, found["modules"])
        seen, read = self._read([found], section, column)
        why = next((WHY_NO_RESULTS[s.state] for s in read.missing), None)
        return {**self._shown(seen, read, sight), "school": {"id": str(found["id"]), "name": found["name"]}, "missing": why, "classes": [_line(x) for x in read.by_class()]}

    def _read(self, schools: list[Row], section: str | None, column: str | None) -> tuple[dict[str, Any], Schooling]:
        """First what each school proclaimed (light), then the one section and column that are shown."""
        open_ = [s for s in schools if RESULTS in self.actor.sees_at(s["modules"])]
        offers = {o.id: o for o in self.palmares.each(open_, self._offers, lambda s: SchoolOffers(s["id"], s["name"], UNREADABLE))}
        found = choices(offers.values())
        chosen = next((c for c in found if c.code == section), None) or next((c for c in found if c.usual), None) or (found[0] if found else None)
        shown = chosen.column(column) if chosen else None
        seen = {"sections": [{"code": c.code, "label": c.label, "columns": [{"code": k, "label": column_label(k)} for k in c.columns]} for c in found],
                "section": chosen.code if chosen else None, "column": shown}
        concerned = [s for s in open_ if chosen and any(o.code == chosen.code for o in offers[s["id"]].offers)]
        read = {x.id: x for x in self.palmares.each(concerned, lambda s, reader, year: self._section(s, reader, year, chosen.code, shown), lambda s: SchoolSection(s["id"], s["name"], UNREADABLE))} if shown else {}
        # a school whose section is another one is not concerned; one that could not be asked is named
        silent = [SchoolSection(s["id"], s["name"], NO_PEDAGOGY if s["id"] not in offers else offers[s["id"]].state) for s in schools if s["id"] not in offers or offers[s["id"]].state != READ]
        waiting = [SchoolSection(s["id"], s["name"], "NOTHING_READ") for s in concerned if not shown]
        return seen, Schooling(tuple([*read.values(), *waiting, *silent]))

    def _offers(self, school: Row, reader: HonoursReader, year: Row | None) -> SchoolOffers:
        if year is None:
            return SchoolOffers(school["id"], school["name"], NO_YEAR)
        proclaimed = reader.proclaimed(year["id"])
        return SchoolOffers(school["id"], school["name"], READ, tuple(Offer(s["code"].upper(), s["official"], dict(proclaimed.get(s["code"].upper(), {})), s["rank"]) for s in reader.sections(year["id"])))

    def _section(self, school: Row, reader: HonoursReader, year: Row, code: str, column: str) -> SchoolSection:
        return SchoolSection.read(school["id"], school["name"], HonoursQueries(reader, _NoNames(), year, self.today).section(code, column))

    def _shown(self, seen: dict[str, Any], read: Schooling, sight: ResultSight) -> dict[str, Any]:
        out = {"organisation": self.actor.organisation_name, **seen, "names": sight.names, "total": _line(read.total), "by_level": [_line(x) for x in read.by_level()], "by_option": [_line(x) for x in read.by_option()]}
        if sight.names:
            out |= {"best": [_laureate(x) for x in read.best()], "best_by_option": [{"label": g, "best": [_laureate(x) for x in found]} for g, found in read.best_by_option()]}
        return out
