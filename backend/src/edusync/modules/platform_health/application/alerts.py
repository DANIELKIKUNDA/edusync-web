"""Platform alerts (lot 2026-10): a component « Hors service » for more than `platform_alert_delay_seconds` (5 min)
opens an incident and sends ONE e-mail to the recipients; its recovery sends ONE resolution e-mail. Every incident is
kept (État du service → Incidents récents). The e-mail goes through the transactional outbox (communications worker).

Limits, documented: when PostgreSQL itself is down nothing can be recorded nor queued here; the external heartbeat
(heartbeat.py, sent after every evaluation, independent of the database and of the e-mails) and the external probes
(deploy/coolify/README.md §9) cover that case and an unreachable server."""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any
from uuid import UUID

from edusync.modules.communications.domain.outbound import Message, Recipient
from edusync.modules.platform_health.domain import incidents as rules
from edusync.modules.platform_health.ports.alerts import IncidentBook, OnCallDirectory, Post


@dataclass(slots=True)
class AlertMail:
    directory: OnCallDirectory
    post: Post

    def recipients(self) -> list[rules.OnCall]:
        return rules.on_call(self.directory.managers(), self.directory.extra())

    def send(self, letter: rules.Letter, key: str, created_by: UUID | None = None) -> int:
        people = self.recipients()
        if people:
            self.post.request(None, Message("PLATFORM", ["EMAIL"], letter.body, [Recipient("USER", p.ref, p.name, email=p.email, user_id=p.user_id) for p in people],
                                            key, created_by, subject=letter.subject, template_code="PLATFORM_ALERT"))
        return len(people)


@dataclass(slots=True)
class EvaluateAlertsHandler:
    book: IncidentBook
    mail: AlertMail
    delay: timedelta

    def evaluate(self, components: list[Mapping[str, Any]], now: datetime) -> dict[str, Any]:
        """One evaluation: open / notify / resolve incidents from a fresh measurement. Returns what happened."""
        out: dict[str, Any] = {"opened": [], "notified": [], "resolved": [], "skipped": not self.book.reserve()}
        if out["skipped"]:
            return out
        down, known = rules.down(components), self.book.open_ones()
        for key, (label, reason) in down.items():
            incident = known.get(key)
            if incident is None:
                incident = self.book.open(key, label, reason, now)
                out["opened"].append(key)
            else:
                incident = incident.seen(reason)
                self.book.still_down(incident, now)
            if incident.due(now, self.delay):
                self._send(incident, rules.outage_letter(incident))
                self.book.notified(incident, now)
                out["notified"].append(key)
        for key, incident in known.items():
            if key in down:
                continue
            self.book.resolved(incident, now)
            if incident.told:
                self._send(incident, rules.recovery_letter(incident, now))
                self.book.resolution_notified(incident, now)
            out["resolved"].append(key)
        return out

    def _send(self, incident: rules.Incident, letter: rules.Letter) -> None:
        self.mail.send(letter, f"platform-incident:{incident.id}:{letter.stage}")
