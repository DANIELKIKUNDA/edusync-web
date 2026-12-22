"""When the automatic weekly / monthly / term reports leave (owner, 2026-11-19 — étape 3).

« La semaine se termine samedi » : the weekly report leaves on Saturday as soon as the day's cash desks are all closed
(from noon), at the latest at 20:00 school time — then with a mention that a desk is still open if so. The monthly one
leaves the same way on the last day of the month (on Saturday when the month ends on a Sunday), the term one at the
end of December, March and June. July and August (holidays): no monthly / term report.

A report already sent for a period (automatically or with the button) is never sent again.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta

from edusync.modules.finance_recovery.domain.digest import period_of
from edusync.modules.finance_recovery.ports.recovery import ScheduledReports


def month_report_day(day: date) -> date:
    nxt = (day.replace(year=day.year + 1, month=1, day=1) if day.month == 12 else day.replace(month=day.month + 1, day=1))
    last = nxt - timedelta(days=1)
    return last - timedelta(days=1) if last.weekday() == 6 else last


def due_kinds(now: datetime, *, sessions_today: int, open_today: int) -> list[str]:
    """Pure: which reports are due at `now` (school local time) given today's cash desks."""
    today = now.date()
    closed = sessions_today > 0 and open_today == 0 and now.hour >= 12
    if not (closed or now.hour >= 20):
        return []
    kinds = []
    if today.weekday() == 5:
        kinds.append("WEEK")
    if today.month not in (7, 8) and today == month_report_day(today):
        kinds.append("MONTH")
        if today.month in (12, 3, 6):
            kinds.append("QUARTER")
    return kinds


def reports_to_send(reports: ScheduledReports, now: datetime) -> list[str]:
    sessions, still_open = reports.desks_of(now.date())
    return [k for k in due_kinds(now, sessions_today=sessions, open_today=still_open) if not reports.already_sent(k, period_of(k, now.date())[0])]
