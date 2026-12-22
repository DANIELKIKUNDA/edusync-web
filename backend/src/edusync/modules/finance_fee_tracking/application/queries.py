"""Situation by family of fees. Owner, 2026-11-17: a section-scoped reader (préfet, directeur…) only ever sees the pupils of
his classes; `scopes` are his own for the right that opened the screen."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol
from uuid import UUID


class FeeSituations(Protocol):
    last_totals: Any

    def year(self, school_id: UUID, year_id: UUID | None = None) -> dict[str, Any] | None: ...
    def scope_classes(self, school_id: UUID, scopes: Any) -> set[UUID] | None: ...
    def taxonomy(self, school_id: UUID, year_id: UUID, class_id=None, section_id=None, currency=None, class_ids=None) -> list[dict[str, Any]]: ...
    def overview(self, school_id: UUID, year_id: UUID, currency: str, *filters: Any, class_ids=None) -> list[dict[str, Any]]: ...
    def students_page(self, school_id: UUID, year_id: UUID, currency: str, *filters: Any, q=None, limit=200, offset=0, class_ids=None) -> tuple[list, int]: ...
    def student_summary(self, school_id: UUID, student_id: UUID, currency: str, class_ids=None) -> dict[str, Any]: ...
    def family_summary(self, school_id: UUID, family_id: UUID, currency: str, class_ids=None) -> dict[str, Any]: ...


@dataclass(slots=True)
class FeeTrackingQueries:
    situations: FeeSituations
    school_id: UUID
    scopes: Any

    def _classes(self):
        return self.situations.scope_classes(self.school_id, self.scopes)

    def taxonomy(self, year_id, class_id, section_id, currency) -> dict[str, Any]:
        year = self.situations.year(self.school_id, year_id)
        items = self.situations.taxonomy(self.school_id, year["id"], class_id, section_id, currency, class_ids=self._classes()) if year else []
        return {"academic_year": year, "items": items}

    def overview(self, year_id, currency, fee_type_id, category_id, class_id, section_id) -> dict[str, Any]:
        year = self.situations.year(self.school_id, year_id)
        items = self.situations.overview(self.school_id, year["id"], currency, fee_type_id, category_id, class_id, section_id, class_ids=self._classes()) if year else []
        return {"academic_year": year, "currency": currency, "items": items}

    def students(self, year_id, currency, fee_type_id, category_id, class_id, section_id, status, *, q, limit, offset) -> dict[str, Any]:
        year = self.situations.year(self.school_id, year_id)
        page = {"academic_year": year, "currency": currency, "items": [], "total": 0, "limit": limit, "offset": offset}
        if not year:
            return page
        items, total = self.situations.students_page(self.school_id, year["id"], currency, fee_type_id, category_id, class_id, section_id, status, q=q, limit=limit,
                                                     offset=offset, class_ids=self._classes())
        return {**page, "items": items, "total": total, "totals": self.situations.last_totals}

    def student(self, student_id, currency) -> dict[str, Any]:
        return self.situations.student_summary(self.school_id, student_id, currency, class_ids=self._classes())

    def family(self, family_id, currency) -> dict[str, Any]:
        return self.situations.family_summary(self.school_id, family_id, currency, class_ids=self._classes())
