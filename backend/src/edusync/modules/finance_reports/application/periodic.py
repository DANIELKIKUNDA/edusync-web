"""Periodic reports: read on screen or in Excel without a number, or issued once as an official numbered PDF."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Any, Callable, Iterable, Mapping
from uuid import UUID

from edusync.modules.finance_reports.domain.periodic import periodic_title
from edusync.modules.finance_reports.ports.reports import OfficialArchive, PeriodicRows, ReportHistory, ReportRegister, ReportTrail


def whole_school(scopes: Iterable[tuple[str, str | None]]) -> bool:
    return any(kind == "SCHOOL" for kind, _ in scopes)


@dataclass(slots=True)
class PeriodicReportQuery:
    rows: PeriodicRows

    def __call__(self, school_id: UUID, start: date, end: date, profile_code: str, *, scopes) -> dict[str, Any]:
        report = self.rows.report_rows(school_id, start_date=start, end_date=end, profile_code=profile_code, scopes=scopes)
        if whole_school(scopes):                    # a cash desk belongs to the school, never to a section
            report["cash_ledger"] = self.rows.cash_ledger(school_id, start_date=start, end_date=end)
        return report


@dataclass(frozen=True, slots=True)
class IssueReport:
    school_id: UUID
    user_id: UUID
    request_key: str
    profile_code: str
    period_type: str
    start: date
    end: date

    def is_the_same_as(self, issued: Mapping[str, Any]) -> bool:
        return ((issued["profile_code"], issued["period_type"], issued["start_date"], issued["end_date"], str(issued["generated_by"]))
                == (self.profile_code, self.period_type, self.start, self.end, str(self.user_id)))


@dataclass(frozen=True, slots=True)
class IssuedReport:
    label: str
    data: bytes
    replayed: bool


@dataclass(slots=True)
class IssueReportHandler:
    """One numbered, archived PDF per request: the same request again returns the exact same bytes and number."""
    rows: PeriodicRows
    register: ReportRegister
    archive: OfficialArchive
    audit: ReportTrail
    render: Callable[[dict[str, Any], str], bytes]

    def __call__(self, request: IssueReport) -> IssuedReport:
        self.register.hold(request.request_key)
        issued = self.register.issued_for(request.request_key)
        if issued:
            return self._again(request, issued)
        report = PeriodicReportQuery(self.rows)(request.school_id, request.start, request.end, request.profile_code, scopes=(("SCHOOL", None),))
        new = self.register.register(request, report)
        label = new["label"]
        data = self.render(report, label)
        generation_id = self.archive.store(data, document_code=f"finance.reports.periodic.{request.profile_code}",
                                           title=f"{periodic_title(report['profile'], request.period_type)} · {label}", file_name=f"rapport_{label}.pdf")
        self.register.attach(new["id"], generation_id)
        self.audit.record("GENERATE_PERIODIC_REPORT", "GeneratedReport", new["id"], {"report": label, "profile": request.profile_code, "period": request.period_type,
                          "start": str(request.start), "end": str(request.end)})
        return IssuedReport(label, data, False)

    def _again(self, request: IssueReport, issued: Mapping[str, Any]) -> IssuedReport:
        if not request.is_the_same_as(issued):
            raise ValueError("Clé déjà utilisée pour un autre rapport")
        if not issued["document_generation_id"] or not issued["object_key"]:
            raise ValueError("Rapport officiel incomplet : contactez un administrateur")
        return IssuedReport(issued["report_label"], self.archive.read(issued["object_key"]), True)


def report_history(history: ReportHistory, capabilities: Iterable[str], limit: int = 200) -> list[dict[str, Any]]:
    """The daily report, recovery exports and cash journal were archived in Documents but missing from this screen: every
    financial report is shown in one history, the numbered official ones unchanged."""
    archived = [{"id": str(x["id"]), "report_label": "Document", "profile_code": x["title"], "period_type": "ARCHIVE", "start_date": "", "end_date": "",
                 "generated_at": x["generated_at"], "document_code": x["document_code"]} for x in history.archived(capabilities)]
    return sorted([*history.official(), *archived], key=lambda x: x["generated_at"], reverse=True)[:limit]


def name_cashiers(rows: list[dict[str, Any]], names_of: Callable[[list[str]], Mapping[str, str]], unknown: str) -> list[dict[str, Any]]:
    ids = sorted({str(r["cashier_id"]) for r in rows if r.get("cashier_id")})
    names = names_of(ids) if ids else {}
    for r in rows:
        r["cashier_name"] = names.get(str(r.get("cashier_id"))) or unknown
    return rows
