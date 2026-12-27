"""The month of an organisation on one page: the other queries side by side, each with its own right. Nothing is computed again."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Any

from edusync.modules.organisations.application.attendance import AttendanceFigures
from edusync.modules.organisations.application.figures import FigureQueries
from edusync.modules.organisations.application.money import MoneyQueries
from edusync.modules.organisations.application.signals import SignalQueries
from edusync.modules.organisations.application.work import WorkQueries
from edusync.modules.organisations.domain.members import OrganisationActor
from edusync.modules.organisations.domain.policy import ATTENDANCE, MONEY


@dataclass(slots=True)
class ReportQueries:
    figures: FigureQueries
    attendance: AttendanceFigures
    money: MoneyQueries
    work: WorkQueries
    signals: SignalQueries
    actor: OrganisationActor
    today: date

    def month(self) -> dict[str, Any]:
        return {"organisation": self.actor.organisation_name, "on": self.today.isoformat(), "figures": self.figures.whole(), "work": self.work.whole(), "alerts": self.signals.mine(self.today)["open"],
                "attendance": self.attendance.whole(None) if ATTENDANCE in self.actor.sees else None, "money": self.money.whole() if MONEY in self.actor.sees else None}
