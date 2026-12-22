"""Report templates of the school, and the preview of what they would count."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any

from edusync.modules.finance_reports.domain.models import SYSTEM_TEMPLATES, check_scope_mode, validate_sections
from edusync.modules.finance_reports.ports.reports import Templates


@dataclass(slots=True)
class TemplateQueries:
    templates: Templates

    def all(self) -> list[dict[str, Any]]:
        return [dict(x, system_template=True, enabled=True) for x in SYSTEM_TEMPLATES] + self.templates.enabled()

    def preview(self, code: str, start: date, end: date, currency: str, *, may_see_other_cash: bool) -> dict[str, Any]:
        template = next((x for x in SYSTEM_TEMPLATES if x["code"] == code), None) or self.templates.by_code(code)
        if template is None:
            raise LookupError("Modèle de rapport introuvable")
        every_cash = template["scope_mode"] == "ALL_CASHIERS"
        if every_cash and not may_see_other_cash:
            raise PermissionError("La consolidation de plusieurs caisses exige un droit de contrôle")
        rows = self.templates.collections(start, end, currency, own_cash_only=not every_cash)
        return {"template": dict(template), "period": {"start": str(start), "end": str(end)}, "currency": currency, "items": rows,
                "total": str(sum((Decimal(str(x["amount"])) for x in rows), Decimal("0"))), "doctrine": "date_encaissement_preserve_annee_origine_obligation"}


@dataclass(slots=True)
class CreateTemplateHandler:
    templates: Templates

    def __call__(self, code: str, label: str, description: str | None, scope_mode: str, sections: list[str]) -> dict[str, Any]:
        check_scope_mode(scope_mode)
        sections = validate_sections(sections)
        # a system template always wins: one with the same code could never be opened
        reserved = any(t["code"] == code for t in SYSTEM_TEMPLATES)
        row = None if reserved else self.templates.add(code, label, description, scope_mode, sections)
        if row is None:
            raise FileExistsError("Un modèle de rapport porte déjà ce code : choisissez-en un autre")
        return row
