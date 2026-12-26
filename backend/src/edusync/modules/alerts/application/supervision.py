"""Vigie EduSync — deterministic school supervision.

It measures facts, opens one durable incident per anomaly, resolves it when the condition disappears, and tells the
people who hold the right to act on it."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any
from uuid import UUID

from edusync.modules.alerts.application.school_alerts import SchoolAlerts
from edusync.modules.alerts.domain.alerts import Alert, holders_of
from edusync.modules.alerts.domain.supervision import Finding, anomalies, reminder
from edusync.modules.alerts.ports.alerts import IncidentBook
from edusync.modules.school_modules.ports.modules import FinanceSwitch


@dataclass(slots=True)
class SupervisionHandler:
    book: IncidentBook
    modules: FinanceSwitch
    alerts: SchoolAlerts

    def evaluate(self, school_id: UUID, now: datetime) -> dict[str, Any]:
        findings = anomalies(self.book.facts(school_id), now)
        if not self.modules.finance_active(school_id):              # no money alert in a school without the finance module
            findings = [f for f in findings if not f.about_money]
        known = {(i["rule_code"], i["fingerprint"]): i for i in self.book.open_incidents(school_id)}
        opened = notified = 0
        for f in findings:
            incident = known.get(f.key)
            if incident:
                incident_id, remind = incident["id"], self._still_there(incident, f, now)
            else:
                incident_id, remind = self.book.open(school_id, f, now), True
                opened += 1
            if remind:
                notified += self._tell(school_id, incident_id, f, now)
        gone = [i["id"] for key, i in known.items() if key not in {f.key for f in findings}]
        self.book.resolve(gone, now)
        return {"findings": len(findings), "opened": opened, "notified": notified, "resolved": len(gone)}

    def _still_there(self, incident: dict[str, Any], finding: Finding, now: datetime) -> bool:
        self.book.refresh(incident["id"], finding, now)
        due = reminder(incident, finding.severity, now)
        if due.escalate:
            self.book.escalate(incident["id"])
        return due.remind

    def _tell(self, school_id: UUID, incident_id: UUID, f: Finding, now: datetime) -> int:
        told = self.alerts.tell(school_id, Alert(holders_of(f.capability, f.scope_type, f.scope_value), f.title, f"{f.summary}\n{f.recommendation}",
                                                 f"vigie:{incident_id}:{now.date()}", f.target, f.severity))
        self.book.reminded(incident_id, now)
        return told
