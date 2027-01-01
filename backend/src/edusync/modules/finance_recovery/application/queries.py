"""Recovery reads. Owner, 2026-11-17: « un préfet dans finance voit toute l'école dans registre des classes, synthèse par
classe, synthèse par section ». Every read is limited to the reader's scope (SCHOOL = all; SECTION/CYCLE/CLASS = only those
classes), here, on the server, not only in the screens."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Any, NamedTuple
from uuid import UUID

from edusync.modules.finance_recovery.domain.direction_report import build_direction_report
from edusync.modules.finance_recovery.domain.followup import class_followup, default_column, fee_groups
from edusync.modules.finance_recovery.domain.monthly import monthly_total
from edusync.modules.finance_recovery.domain.pilotage import CURRENCIES, by_fee_breakdown, cash_cards, week_start, year_money_start
from edusync.modules.finance_recovery.domain.refusals import NoSchoolYear, NotFound, OutOfScope
from edusync.modules.finance_recovery.domain.summaries import by_section, summary_scope_line, summary_title, total_row
from edusync.modules.finance_recovery.ports.recovery import CashMovements, RecoveryReads


class Summary(NamedTuple):
    year: dict[str, Any]
    school: dict[str, Any]
    rows: list[dict[str, Any]]
    total: dict[str, Any]
    title: str
    scope: str


@dataclass(slots=True)
class RecoveryQueries:
    reads: RecoveryReads
    school_id: UUID
    scopes: Any

    def year(self, year_id: UUID | None) -> dict[str, Any]:
        year = self.reads.year(self.school_id, year_id)
        if not year:
            raise NoSchoolYear
        return year

    def visible(self) -> set[UUID] | None:
        return self.reads.scope_classes(self.school_id, self.scopes)

    def _require_class(self, class_id: UUID | None) -> None:
        mine = self.visible()
        if mine is not None and class_id not in mine:
            raise OutOfScope("Cette classe est hors de votre périmètre")

    def _my_classes(self, year: dict[str, Any], mine: set[UUID] | None) -> list[dict[str, Any]]:
        return [c for c in self.reads.classes(self.school_id, year["id"]) if mine is None or c["id"] in mine]

    def monthly(self, year_id: UUID | None, currency: str):
        year = self.year(year_id)
        rows = self.reads.monthly(self.school_id, year["id"], currency, scopes=self.scopes)
        return year, self.reads.school_identity(self.school_id), rows, monthly_total(rows)

    def classes(self, year_id: UUID | None):
        year = self.year(year_id)
        return year, self._my_classes(year, self.visible())

    def sections(self, year_id: UUID | None) -> list[dict[str, Any]]:
        year, mine = self.year(year_id), self.visible()
        items = self.reads.section_list(self.school_id, year["id"])
        if mine is None:
            return items
        sections = {c["section_id"] for c in self._my_classes(year, mine)}
        return [s for s in items if s["id"] in sections]

    def fees(self, year_id: UUID | None, section_id: UUID | None) -> list[dict[str, Any]]:
        return self.reads.fees(self.school_id, self.year(year_id)["id"], section_id)

    def class_register(self, year_id: UUID | None, class_id: UUID, currency: str):
        year = self.year(year_id)
        self._require_class(class_id)
        register = self.reads.class_register(self.school_id, year["id"], class_id, currency)
        if not register:
            raise NotFound("Classe introuvable")
        return year, self.reads.register_identity(self.school_id), register

    def class_registers(self, year_id: UUID | None, section_id: UUID | None, currency: str):
        """Every register of one section, or of the whole scope when no section is given."""
        year = self.year(year_id)
        classes = [c for c in self._my_classes(year, self.visible()) if section_id is None or c["section_id"] == section_id]
        registers = [r for c in classes if (r := self.reads.class_register(self.school_id, year["id"], c["id"], currency))]
        if not registers:
            raise NotFound("Aucun registre disponible pour ce périmètre")
        return year, self.reads.register_identity(self.school_id), registers

    def followup(self, class_id: UUID, year_id: UUID | None, currency: str, column: str | None, cumulative: bool):
        year, school, register = self.class_register(year_id, class_id, currency)
        chosen = column or default_column(register)
        out = {"class_label": register["class_label"], "currency": currency, "fees": [], "data": None}
        if chosen:
            try:
                out = {**out, "fees": fee_groups(register["columns"]), "data": class_followup(register, chosen, cumulative)}
            except LookupError as e:
                raise NotFound(str(e)) from e
        return year, school, out

    def summary(self, kind: str, year_id: UUID | None, currency: str, class_id: UUID | None = None, section_id: UUID | None = None,
                period_order: int | None = None, fee_type_id: UUID | None = None) -> Summary:
        year, mine = self.year(year_id), self.visible()
        targeted = {}
        if kind == "class":
            self._require_class(class_id)
            rows = [{"label": r["month_label"], **r} for r in self.reads.class_monthly(self.school_id, year["id"], class_id, currency)]
        else:
            targeted = {"fee_type_id": fee_type_id, "period_order": period_order}
            per_class = self.reads.scope_summary(self.school_id, year["id"], currency, section_id if kind == "section" else None, period_order, fee_type_id)
            per_class = [r for r in per_class if mine is None or r["class_id"] in mine]
            rows = [{"label": r["class_label"], **r} for r in per_class] if kind == "section" else by_section(per_class)
        labels = self.reads.summary_scope(self.school_id, year["id"], class_id=class_id if kind == "class" else None,
                                          section_id=section_id if kind == "section" else None, fee_type_id=targeted.get("fee_type_id"),
                                          period_order=targeted.get("period_order"))
        return Summary(year, self.reads.school_identity(self.school_id), rows, total_row(rows, sum_counts=kind != "class"),
                       summary_title(kind, whole_school=mine is None, period_order=period_order, fee_type_id=fee_type_id), summary_scope_line(kind, labels))

    def direction_report(self, year_id: UUID | None, currency: str, fee_type_id: UUID | None, period_order: int | None, as_of: date):
        year = self.year(year_id)
        fee_label = period_label = None
        if fee_type_id is not None:
            fee_label, period_label = self.reads.fee_label(self.school_id, fee_type_id, period_order)
            if fee_label is None:
                raise NotFound("Type de frais introuvable")
        elif period_order is not None:
            # owner 2026-11-29: « Septembre : 6 non en ordre » → those pupils, every fee of that month (minerval, pratique…)
            fee_label, period_label = "Tous les frais", self.reads.period_label(self.school_id, period_order)
        charges, exempt = self.reads.direction_report_rows(self.school_id, year["id"], currency, as_of=as_of, fee_type_id=fee_type_id,
                                                           period_order=period_order, scopes=self.scopes)
        report = build_direction_report(charges, exempt, as_of=as_of, currency=currency, fee_label=fee_label, period_label=period_label)
        return year, self.reads.school_identity(self.school_id), report

    def unpaid_badge(self, currency: str, today: date) -> dict[str, Any]:
        """Badge « Impayés » of the phone bar (owner, 2026-11-30): EXACTLY the list « Qui n'a pas payé ? » of today (every fee
        already due, the reader's scope), so the number on the badge is the number of pupils the list shows."""
        try:
            total = self.direction_report(None, currency, None, None, today)[2].get("total") or {}
        except NoSchoolYear:
            total = {}
        return {"currency": currency, "not_in_order": int(total.get("not_in_order") or 0), "remaining": str(total.get("remaining") or 0)}

    def cash_days(self, year_id: UUID | None, cash: CashMovements) -> dict[str, Any]:
        """The cash desks' money day by day since the start of the year's money (owner, 31/12/2026): kept on the device,
        any period is answered there by adding days, with the very movements of the « pilotage » cards."""
        year, today = self.year(year_id), cash.business_day()
        start = year_money_start(year, today)
        days = cash.daily(year["id"], today, start)
        money = lambda rows, *keys: [{**{k: (str(r[k]) if k == "day" else r[k]) for k in keys}, "amount": str(r["amount"])} for r in rows]
        return {"academic_year": {"id": str(year["id"]), "label": year["label"]}, "from": str(start), "to": str(today),
                "received": money(days["received"], "day", "currency"), "received_by_fee": money(days["received_by_fee"], "day", "currency", "fee"),
                "expenses": money(days["expenses"], "day", "currency")}

    def pilotage(self, year_id: UUID | None, cash: CashMovements, *, sees_cash: bool) -> dict[str, Any]:
        """Cash desks are school-wide: their money only for whoever supervises them. A section leader (préfet, direction de
        section) given the finances follows the recovery of HIS section only (scoped like the tables)."""
        year, today = self.year(year_id), cash.business_day()
        start = year_money_start(year, today)
        cards = None
        if sees_cash:
            cards = cash_cards(cash.received(year["id"], today, start), cash.expenses(today), by_fee_breakdown(cash.received_by_fee(year["id"], today, start)))
        recovery = {}
        for cur in CURRENCIES:
            total = monthly_total(self.reads.monthly(self.school_id, year["id"], cur, scopes=self.scopes))
            recovery[cur] = {"expected": str(total["expected"]), "regularized": str(total["regularized_total"]), "remaining": str(total["remaining"]),
                             "rate": str(total["recovery_rate"]),
                             # owner 2026-11-29: the card split by fee type (minerval, frais de pratique, frais connexes…)
                             "by_fee": self.reads.remaining_by_fee(self.school_id, year["id"], cur, scopes=self.scopes)}
        return {"academic_year": {"id": str(year["id"]), "label": year["label"], "start_date": str(year["start_date"]), "period_start": str(start)},
                "today": str(today), "week_start": str(week_start(today)), "month_start": str(today.replace(day=1)), "cash": cards, "recovery": recovery}
