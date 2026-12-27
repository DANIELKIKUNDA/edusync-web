"""The dashboards of an organisation, reading side only: the whole, then one school. Nothing here computes or decides."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any
from uuid import UUID

from edusync.modules.effectifs.domain.models import FGT
from edusync.modules.organisations.domain.figures import WHY_MISSING, ClassFigures, Line, Sight, Synthesis
from edusync.modules.organisations.domain.members import OrganisationActor
from edusync.modules.organisations.ports.reading import Portfolio, SchoolCounts
from edusync.shared.application.errors import NotFound


def _people(count: FGT) -> dict[str, int]:
    return {"girls": count.female, "boys": count.male, "total": count.total}


def _line(line: Line, sight: Sight) -> dict[str, Any]:
    seen = {"code": line.code, "label": line.label, "schools": line.schools, "classes": line.classes, "pupils": _people(line.active), "girls_share": line.girls_share,
            "per_class": line.per_class, "largest": line.largest, "detail": [_line(d, sight) for d in line.detail]}
    if sight.movements:
        seen |= {"enrolled": _people(line.enrolled), "dropouts": _people(line.abandoned), "transfers": _people(line.transferred), "deaths": line.deceased.total,
                 "dropout_rate": line.dropout_rate, "alarming": sight.alarming(line)}
    return seen


def _class(one: ClassFigures, sight: Sight) -> dict[str, Any]:
    seen = {"id": str(one.id), "label": one.label, "section": one.section.label, "level": one.level.label, "pupils": _people(one.active)}
    return seen | ({"dropouts": _people(one.abandoned), "transfers": _people(one.transferred), "deaths": one.deceased.total} if sight.movements else {})


@dataclass(slots=True)
class FigureQueries:
    portfolio: Portfolio
    counts: SchoolCounts
    actor: OrganisationActor

    def whole(self) -> dict[str, Any]:
        sight, schools = Sight.of(self.actor), self.portfolio.schools(self.actor.organisation_id)
        figures = Synthesis(tuple(self.counts.of(list(schools))))
        return {**self._synthesis(figures, sight), "schools": len(schools), "by_school": [_line(x, sight) for x in figures.by_school()],
                "most_dropouts": [_line(x, sight) for x in figures.most_dropouts()] if sight.movements else [],
                "missing": [{"id": str(s.id), "name": s.name, "why": WHY_MISSING[s.state]} for s in figures.missing]}

    def school(self, school_id: UUID) -> dict[str, Any]:
        sight, found = Sight.of(self.actor), self.portfolio.school(self.actor.organisation_id, school_id)
        if found is None:
            raise NotFound("École introuvable dans votre organisation")
        figures = Synthesis(tuple(self.counts.of([found])))
        one = figures.schools[0]
        return {**self._synthesis(figures, sight), "school": {"id": str(one.id), "name": one.name, "place": one.place, "code": found["code"], "sees": sorted(self.actor.sees_at(found["modules"]))},
                "missing": WHY_MISSING.get(one.state), "classes": [_class(c, sight) for c in one.classes]}

    def _synthesis(self, figures: Synthesis, sight: Sight) -> dict[str, Any]:
        return {"organisation": self.actor.organisation_name, "movements": sight.movements, "dropout_alert": sight.dropout_alert, "years": figures.years,
                "total": _line(figures.total, sight), "by_section": [_line(x, sight) for x in figures.by_section()],
                "by_level": [_line(x, sight) for x in figures.by_level()], "by_option": [_line(x, sight) for x in figures.by_option()]}
