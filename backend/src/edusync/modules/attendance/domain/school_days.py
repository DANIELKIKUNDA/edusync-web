"""Which days the roll is called (owner, 2026-12-24). Pure rules.

The school works Monday to Friday or Monday to Saturday; no call on a public holiday nor during the holidays. Once a day;
maternelle and primaire may call twice (entry and exit) when the school chooses it — never imposed.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

ENTRY, EXIT = "ENTRY", "EXIT"
MAY_CALL_TWICE = ("MATERNELLE", "PRIMAIRE")
# Legal holidays with a fixed date (RDC), proposed to the school, which confirms them.
LEGAL = ((1, 1, "Nouvel An"), (1, 4, "Martyrs de l’indépendance"), (1, 16, "Laurent-Désiré Kabila"), (1, 17, "Patrice Emery Lumumba"),
         (4, 6, "Simon Kimbangu"), (5, 1, "Fête du travail"), (5, 17, "Journée de la révolution"), (6, 30, "Fête de l’indépendance"),
         (8, 1, "Fête des parents"), (12, 25, "Noël"))


class AttendanceError(ValueError):
    """A rule refuses; the message is for the person."""


@dataclass(frozen=True, slots=True)
class DayOff:
    label: str
    starts_on: date
    ends_on: date

    @classmethod
    def of(cls, label: str, starts_on: date, ends_on: date, year_start: date, year_end: date) -> DayOff:
        name = " ".join((label or "").split())
        if len(name) < 3 or len(name) > 80:
            raise AttendanceError("Donnez un nom à ce congé (3 à 80 lettres).")
        if ends_on < starts_on:
            raise AttendanceError("La fin du congé est avant son début.")
        if starts_on < year_start or ends_on > year_end:
            raise AttendanceError("Ces dates sont en dehors de l’année scolaire.")
        return cls(name, starts_on, ends_on)


@dataclass(frozen=True, slots=True)
class SchoolDays:
    year_start: date
    year_end: date
    saturday: bool = False
    twice: frozenset[str] = frozenset()
    off: tuple[DayOff, ...] = ()

    def closed(self, day: date) -> str | None:
        """Why there is no call that day; None = a school day."""
        if day < self.year_start or day > self.year_end:
            return "Hors de l’année scolaire"
        for d in self.off:
            if d.starts_on <= day <= d.ends_on:
                return d.label
        if day.weekday() == 6:
            return "Dimanche"
        if day.weekday() == 5 and not self.saturday:
            return "Samedi"
        return None

    def moments(self, section_code: str) -> tuple[str, ...]:
        return (ENTRY, EXIT) if section_code.upper() in self.twice else (ENTRY,)

    def open_days(self, since: date, until: date) -> list[date]:
        return [d for d in days_between(since, until) if self.closed(d) is None]

    def missing_calls(self, section_code: str, since: date, until: date, made: int) -> int:
        """The calls that should have been made these days, less those made."""
        return max(0, len(self.open_days(since, until)) * len(self.moments(section_code)) - made)

    def next_open(self, day: date) -> date | None:
        """The first school day after `day` (« les cours reprennent le… »)."""
        while day < self.year_end:
            day += timedelta(days=1)
            if self.closed(day) is None:
                return day
        return None

    def missing_holidays(self) -> list[DayOff]:
        """Legal holidays of the year that no day off covers yet and that fall on a day of class."""
        out = []
        for year in range(self.year_start.year, self.year_end.year + 1):
            for month, d, label in LEGAL:
                day = date(year, month, d)
                if self.closed(day) is None:
                    out.append(DayOff(label, day, day))
        return sorted(out, key=lambda x: x.starts_on)


def days_between(since: date, until: date) -> list[date]:
    return [since + timedelta(days=i) for i in range((until - since).days + 1)]


def month_of(day: date) -> tuple[date, date]:
    first = day.replace(day=1)
    return first, (first + timedelta(days=31)).replace(day=1) - timedelta(days=1)


def check_twice(sections: list[str]) -> frozenset[str]:
    wanted = frozenset(s.strip().upper() for s in sections)
    if wanted - set(MAY_CALL_TWICE):
        raise AttendanceError("Deux appels par jour : seulement pour la maternelle et le primaire.")
    return wanted
