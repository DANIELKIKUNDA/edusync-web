"""This year beside last year, reading side only: the whole, one school, then the results. The rules are in the domain."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Any
from uuid import UUID

from edusync.modules.organisations.domain.evolution import NO_LAST_YEAR, WHY_NOT_COMPARED, Change, Evolution, RateChange, SchoolEvolution, SchoolYear, compare_results, proclaimed_both, same_day, year_before
from edusync.modules.organisations.domain.figures import NO_YEAR, UNREADABLE, Sight
from edusync.modules.organisations.domain.members import OrganisationActor
from edusync.modules.organisations.domain.policy import RESULTS
from edusync.modules.organisations.domain.schooling import Offer, ResultSight, Schooling, SchoolOffers, SchoolSection, choices, column_label
from edusync.modules.organisations.ports.reading import Portfolio, Row, SchoolYears, YearBook
from edusync.modules.pedagogy.application.honours import HonoursQueries
from edusync.shared.application.errors import NotFound


class _NoNames:
    """The titulars are not shown here: their names are not asked."""
    def find(self, user_ids):
        return {}


def _line(x: Change, sight: Sight) -> dict[str, Any]:
    seen = {"code": x.code, "label": x.label, "schools": x.schools, "pupils": x.enrolled.total, "pupils_last": x.enrolled_last.total, "difference": x.difference, "growth": x.growth,
            "shrinking": x.shrinking, "girls_share": x.girls_share, "girls_share_last": x.girls_share_last, "detail": [_line(d, sight) for d in x.detail]}
    if sight.movements:
        seen |= {"dropouts": x.left, "dropout_rate": x.dropout_rate, "dropouts_same_day": x.left_same_day, "dropout_rate_same_day": x.dropout_rate_same_day, "dropouts_last_year": x.left_last_year,
                 "new": x.new, "expected": x.expected, "back": x.back, "not_back": x.not_back, "back_rate": x.back_rate}
    return seen


def _rate(x: RateChange) -> dict[str, Any]:
    return {"code": x.code, "label": x.label, "rate": float(x.now), "rate_last": float(x.last), "difference": float(x.difference)}


@dataclass(slots=True)
class EvolutionQueries:
    portfolio: Portfolio
    books: SchoolYears
    actor: OrganisationActor
    today: date

    def whole(self) -> dict[str, Any]:
        sight, schools = Sight.of(self.actor), list(self.portfolio.schools(self.actor.organisation_id))
        found = Evolution(tuple(self.books.each(schools, self._school, _unreadable)))
        return {**self._shown(found, sight), "schools": len(schools), "by_school": [_line(x, sight) for x in found.by_school()],
                "missing": [{"id": str(s.id), "name": s.name, "why": WHY_NOT_COMPARED[s.state]} for s in found.missing]}

    def school(self, school_id: UUID) -> dict[str, Any]:
        sight, one = Sight.of(self.actor), self._own(school_id)
        found = Evolution(tuple(self.books.each([one], self._school, _unreadable)))
        return {**self._shown(found, sight), "school": {"id": str(one["id"]), "name": one["name"]}, "missing": next((WHY_NOT_COMPARED[s.state] for s in found.missing), None)}

    def results(self, school_id: UUID | None, section: str | None, column: str | None) -> dict[str, Any]:
        ResultSight.of(self.actor)
        if school_id is not None:
            one = self._own(school_id)
            self.actor.require_at(RESULTS, one["modules"])
        schools = [s for s in ([one] if school_id is not None else self.portfolio.schools(self.actor.organisation_id)) if RESULTS in self.actor.sees_at(s["modules"])]
        offers = self.books.each(schools, self._offers, lambda s: SchoolOffers(s["id"], s["name"], UNREADABLE))
        found = [c for c in choices(offers) if c.columns]
        chosen = next((c for c in found if c.code == section), None) or next(iter(found), None)
        shown = chosen.column(column) if chosen else None
        whole, lines = None, []
        if chosen and shown:
            able = {o.id for o in offers if any(x.code == chosen.code and shown in x.proclaimed for x in o.offers)}
            pairs = [p for p in self.books.each([s for s in schools if s["id"] in able], lambda s, book: self._sections(s, book, chosen.code, shown), lambda s: None) if p]
            whole, lines = compare_results(Schooling(tuple(p[0] for p in pairs)), Schooling(tuple(p[1] for p in pairs)))
        return {"sections": [{"code": c.code, "label": c.label, "columns": [{"code": k, "label": column_label(k)} for k in c.columns]} for c in found], "section": chosen.code if chosen else None,
                "column": shown, "total": _rate(whole) if whole else None, "by_school": [_rate(x) for x in lines]}

    def _own(self, school_id: UUID) -> Row:
        found = self.portfolio.school(self.actor.organisation_id, school_id)
        if found is None:
            raise NotFound("École introuvable dans votre organisation")
        return found

    @staticmethod
    def _pair(book: YearBook) -> tuple[SchoolYear | None, SchoolYear | None]:
        now, every = book.years()
        return now, year_before(every, now) if now else None

    def _school(self, school: Row, book: YearBook) -> SchoolEvolution:
        now, last = self._pair(book)
        if now is None or last is None:
            return SchoolEvolution(school["id"], school["name"], NO_YEAR if now is None else NO_LAST_YEAR)
        return SchoolEvolution.read(school["id"], school["name"], now, last, book.levels(now.id, other=last.id, until=min(self.today, now.end)), book.levels(last.id, other=now.id, until=same_day(self.today, now, last)))

    def _offers(self, school: Row, book: YearBook) -> SchoolOffers:
        now, last = self._pair(book)
        if now is None or last is None:
            return SchoolOffers(school["id"], school["name"], NO_LAST_YEAR)

        def of(year: SchoolYear) -> list[Offer]:
            done = book.honours.proclaimed(year.id)
            return [Offer(s["code"].upper(), s["official"], dict(done.get(s["code"].upper(), {})), s["rank"]) for s in book.honours.sections(year.id)]
        return proclaimed_both(school["id"], school["name"], of(now), of(last))

    def _sections(self, school: Row, book: YearBook, code: str, column: str) -> tuple[SchoolSection, SchoolSection]:
        now, last = self._pair(book)

        def of(year: SchoolYear) -> SchoolSection:
            known = {"id": year.id, "label": year.label, "start_date": year.start, "end_date": year.end}
            return SchoolSection.read(school["id"], school["name"], HonoursQueries(book.honours, _NoNames(), known, self.today).section(code, column))
        return of(now), of(last)  # type: ignore[arg-type]

    def _shown(self, found: Evolution, sight: Sight) -> dict[str, Any]:
        return {"organisation": self.actor.organisation_name, "movements": sight.movements, "years": [{"last": a, "now": b} for a, b in found.years], "total": _line(found.total, sight),
                "by_section": [_line(x, sight) for x in found.by_section()], "by_level": [_line(x, sight) for x in found.by_level()]}


def _unreadable(school: Row) -> SchoolEvolution:
    return SchoolEvolution(school["id"], school["name"], UNREADABLE)
