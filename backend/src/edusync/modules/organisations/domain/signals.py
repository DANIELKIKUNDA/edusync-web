"""What is worth telling those who follow several schools (owner, 2026-12-27: « comment le système signale certaines anomalies
comparatives entre les écoles »). Pure rules and words.

A school is compared with the OTHER schools of the organisation, in percentage and at the same level, never judged on two or
three pupils. Two degrees: to watch, urgent. The limits of the dropouts and of the payments are those of the organisation."""
from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from uuid import UUID

from edusync.modules.attendance.domain.school_days import SchoolDays
from edusync.modules.organisations.domain.figures import READ, SchoolFigures, Synthesis
from edusync.modules.organisations.domain.money import MoneySynthesis, SchoolMoney
from edusync.modules.organisations.domain.policy import ATTENDANCE, HEADCOUNTS, MONEY, MOVEMENTS, RESULTS, Policy

WATCH, URGENT = "WATCH", "URGENT"
DROPOUTS, SHRINKING, CROWDED, SILENT = "DROPOUTS", "SHRINKING", "CROWDED", "SILENT"
CALLS, ABSENCES, SUCCESS = "CALLS", "ABSENCES", "SUCCESS"
PAYMENTS, SLOWING, CANCELLED, DESK_OPEN = "PAYMENTS", "SLOWING", "CANCELLED", "DESK_OPEN"
SUBJECT_OF = {DROPOUTS: MOVEMENTS, SHRINKING: MOVEMENTS, CROWDED: HEADCOUNTS, SILENT: HEADCOUNTS, CALLS: ATTENDANCE, ABSENCES: ATTENDANCE,
              SUCCESS: RESULTS, PAYMENTS: MONEY, SLOWING: MONEY, CANCELLED: MONEY, DESK_OPEN: MONEY}

FEW_PUPILS = 3                       # fewer dropouts than this never make an alert
CROWDED_FROM = 70                    # pupils in one class
SILENT_AFTER, SILENT_AFTER_UNSURE = 5, 15      # school days; more when the school has not written its holidays
CALLS_OVER = 5                       # the last school days looked at
MANY_MARKS = 200                     # presences noted, before an absence rate means something
ABSENCE_WATCH, ABSENCE_URGENT = 5, 10          # percent (the two degrees of the Michigan early warning guide)
ENOUGH_RANKED, FAR_BEHIND = 15, 20             # pupils ranked; points under the other schools
FALL_PEOPLE, FALL_PAYMENTS = 5, 15             # percent of the pupils; points of the payment rate, in a month
MANY_CANCELLED = 5


@dataclass(frozen=True, slots=True)
class ClassResult:
    level: str
    level_label: str
    column: str
    column_label: str
    ranked: int
    passed: int


@dataclass(frozen=True, slots=True)
class SchoolLife:
    """How a school lives, besides its pupils and its money."""
    last_use: date | None = None
    days: SchoolDays | None = None
    calls: int = 0                    # classes called over the last school days
    ever_called: bool = False
    marks: int = 0                    # presences noted over the last thirty days, and the absent among them
    absent: int = 0
    receipts: int = 0                 # over the last seven days
    cancelled: int = 0
    desk_open_since: date | None = None
    results: tuple[ClassResult, ...] = ()


@dataclass(frozen=True, slots=True)
class Before:
    """The same school a month ago, when it was already looked at."""
    year: str | None
    pupils: int
    unpaid: float | None


@dataclass(frozen=True, slots=True)
class Observed:
    """One school today. A part that could not be read, or that may not be seen, is None: nothing is said of it."""
    id: UUID
    name: str
    sees: frozenset[str]
    figures: SchoolFigures
    life: SchoolLife | None = None
    money: SchoolMoney | None = None
    before: Before | None = None

    @property
    def pupils(self) -> int:
        return Synthesis((self.figures,)).total.active.total

    @property
    def unpaid(self) -> float | None:
        """Percent still owed out of what is already to be paid, in the worse currency."""
        rate = MoneySynthesis((self.money,)).total.worst_rate if self.money and self.money.state == READ else None
        return None if rate is None else float(100 - rate)

    def readable(self, subject: str) -> bool:
        """An alert is over only when the school could really be looked at."""
        if subject not in self.sees:
            return False
        if subject == MONEY:
            return self.money is not None and self.life is not None
        return self.figures.state == READ and (subject == MOVEMENTS or self.life is not None)


@dataclass(frozen=True, slots=True)
class Observation:
    """`measure`: the greater, the worse, whatever the kind."""
    school_id: UUID
    kind: str
    level: str
    measure: float
    title: str
    body: str

    @property
    def subject(self) -> str:
        return SUBJECT_OF[self.kind]


def number(value: float) -> str:
    return f"{value:.0f}" if value == int(value) else f"{value:.1f}".replace(".", ",")


def _mean(values: Iterable[float | None]) -> float | None:
    held = [v for v in values if v is not None]
    return sum(held) / len(held) if held else None


def _than_others(mean: float | None) -> str:
    return "" if mean is None else f", contre {number(round(mean, 1))} % en moyenne dans vos autres écoles"


def observe(schools: Sequence[Observed], policy: Policy, today: date) -> list[Observation]:
    found: list[Observation] = []
    for s in schools:
        others = [o for o in schools if o.id != s.id]
        for rule, subject in ((_leaving, MOVEMENTS), (_crowded, HEADCOUNTS), (_silent, HEADCOUNTS), (_calls, ATTENDANCE), (_absences, ATTENDANCE),
                              (_success, RESULTS), (_payments, MONEY), (_desk, MONEY)):
            if s.readable(subject):
                found += rule(s, [o for o in others if o.readable(subject)], policy, today)
    return found


def _rate(s: Observed) -> float:
    return Synthesis((s.figures,)).total.dropout_rate


def _leaving(s: Observed, others: list[Observed], policy: Policy, _today: date) -> list[Observation]:
    total, rate, mean = Synthesis((s.figures,)).total, _rate(s), _mean(_rate(o) for o in others)
    gone = total.abandoned.total
    if gone >= FEW_PUPILS:
        level = URGENT if rate >= policy.dropout_alert else WATCH if gone > FEW_PUPILS and mean is not None and rate >= max(2 * mean, policy.dropout_alert / 3) else None
        if level:
            return [Observation(s.id, DROPOUTS, level, rate, "Beaucoup d’abandons", f"{gone} élèves ont abandonné, soit {number(rate)} % des inscrits{_than_others(mean)}.")]
    if s.before and s.before.pupils and s.before.year == s.figures.year:
        lost = s.before.pupils - s.pupils
        fall = round(lost * 100 / s.before.pupils, 1)
        if lost > FEW_PUPILS and fall >= FALL_PEOPLE:
            return [Observation(s.id, SHRINKING, WATCH, fall, "Le nombre d’élèves baisse", f"{lost} élèves de moins qu’il y a un mois ({s.before.pupils}, puis {s.pupils}).")]
    return []


def _crowded(s: Observed, _others: list[Observed], _policy: Policy, _today: date) -> list[Observation]:
    full = sorted((c for c in s.figures.classes if c.active.total >= CROWDED_FROM), key=lambda c: (-c.active.total, c.label))
    if not full:
        return []
    top = full[0]
    more = f" {len(full)} classes ont {CROWDED_FROM} élèves ou plus." if len(full) > 1 else ""
    return [Observation(s.id, CROWDED, WATCH, float(top.active.total), "Classe très chargée", f"{top.label} a {top.active.total} élèves.{more}")]


def _silent(s: Observed, _others: list[Observed], _policy: Policy, today: date) -> list[Observation]:
    life = s.life
    if life is None or life.last_use is None or life.days is None or life.days.closed(today):
        return []
    idle = len(life.days.open_days(life.last_use + timedelta(days=1), today - timedelta(days=1)))
    if idle < (SILENT_AFTER if _writes_its_holidays(life.days) else SILENT_AFTER_UNSURE):
        return []
    return [Observation(s.id, SILENT, WATCH, float(idle), "École silencieuse", f"Personne n’a ouvert EduSync depuis {idle} jours de classe (dernière fois le {life.last_use:%d/%m/%Y}).")]


def _writes_its_holidays(days: SchoolDays) -> bool:
    """A week off or more is written: then the days left are really days of class."""
    return any((d.ends_on - d.starts_on).days >= 6 for d in days.off)


def _expected_calls(s: Observed, today: date) -> int:
    return len(last_school_days(s.life.days, today)) * sum(1 for c in s.figures.classes if c.active.total) if s.life and s.life.days else 0


def last_school_days(days: SchoolDays | None, today: date) -> list[date]:
    """The last days of class before today. Holidays do not count: during them nothing is expected."""
    return days.open_days(today - timedelta(days=7), today - timedelta(days=1))[-CALLS_OVER:] if days else []


def _calls(s: Observed, _others: list[Observed], _policy: Policy, today: date) -> list[Observation]:
    wanted = _expected_calls(s, today)
    # a school that never calls has chosen so; no call anywhere for days looks like holidays that nobody wrote
    if s.life is None or not s.life.ever_called or not s.life.calls or not wanted:
        return []
    missing = max(0, wanted - s.life.calls)
    share = round(missing * 100 / wanted, 1)
    if share <= 50:
        return []
    return [Observation(s.id, CALLS, WATCH, share, "Appels non faits", f"{missing} appels sur {wanted} n’ont pas été faits pendant les derniers jours de classe.")]


def _absence(s: Observed) -> float | None:
    return round(s.life.absent * 100 / s.life.marks, 1) if s.life and s.life.marks >= MANY_MARKS else None


def _absences(s: Observed, others: list[Observed], _policy: Policy, _today: date) -> list[Observation]:
    rate, mean = _absence(s), _mean(_absence(o) for o in others)
    if rate is None:
        return []
    level = URGENT if rate >= ABSENCE_URGENT else WATCH if rate >= ABSENCE_WATCH and (mean is None or rate >= 2 * mean) else None
    return [Observation(s.id, ABSENCES, level, rate, "Beaucoup d’absences", f"{number(rate)} % d’absences ces 30 derniers jours{_than_others(mean)}.")] if level else []


def _pass_rates(s: Observed) -> dict[tuple[str, str], tuple[float, ClassResult]]:
    groups: dict[tuple[str, str], list[ClassResult]] = {}
    for r in s.life.results if s.life else ():
        if r.level:
            groups.setdefault((r.level, r.column), []).append(r)
    rates = {}
    for key, rows in groups.items():
        ranked = sum(r.ranked for r in rows)
        if ranked >= ENOUGH_RANKED:
            rates[key] = (round(sum(r.passed for r in rows) * 100 / ranked, 1), rows[0])
    return rates


def _success(s: Observed, others: list[Observed], _policy: Policy, _today: date) -> list[Observation]:
    """The same level and the same proclaimed period, or no comparison at all."""
    theirs = [_pass_rates(o) for o in others]
    gaps = []
    for key, (rate, one) in _pass_rates(s).items():
        mean = _mean(t[key][0] for t in theirs if key in t)
        if mean is not None and mean - rate >= FAR_BEHIND:
            gaps.append((round(mean - rate, 1), rate, mean, one))
    if not gaps:
        return []
    gap, rate, mean, one = max(gaps, key=lambda g: g[0])
    return [Observation(s.id, SUCCESS, WATCH, gap, "Résultats loin derrière", f"{one.level_label}, {one.column_label} : {number(rate)} % de réussite{_than_others(mean)}.")]


def _payments(s: Observed, others: list[Observed], policy: Policy, _today: date) -> list[Observation]:
    unpaid = s.unpaid
    if unpaid is None:
        return []
    if 100 - unpaid < policy.payment_alert:
        mean = _mean(None if o.unpaid is None else 100 - o.unpaid for o in others)
        return [Observation(s.id, PAYMENTS, URGENT, unpaid, "Paiements trop bas", f"{number(round(100 - unpaid, 1))} % payé sur ce qui est déjà à payer{_than_others(mean)}. Votre alerte est à {policy.payment_alert} %.")]
    fall = _fall(s)
    calm = _mean(_fall(o) for o in others)
    # a new month to pay lowers every school at once: only a fall that the others do not have is worth telling
    if fall is not None and calm is not None and fall >= FALL_PAYMENTS and fall - calm >= FALL_PAYMENTS:
        return [Observation(s.id, SLOWING, WATCH, fall, "Les paiements ralentissent", f"{number(round(100 - unpaid, 1))} % payé : {number(fall)} points de moins qu’il y a un mois, plus que dans vos autres écoles.")]
    return []


def _fall(s: Observed) -> float | None:
    return round(s.unpaid - s.before.unpaid, 1) if s.unpaid is not None and s.before and s.before.unpaid is not None and s.before.year == s.figures.year else None


def _desk(s: Observed, _others: list[Observed], _policy: Policy, today: date) -> list[Observation]:
    life, found = s.life, []
    if life and life.cancelled >= MANY_CANCELLED and life.cancelled * 20 >= life.receipts:
        found.append(Observation(s.id, CANCELLED, URGENT, float(life.cancelled), "Beaucoup de reçus annulés", f"{life.cancelled} reçus annulés en 7 jours, pour {life.receipts} reçus faits."))
    if life and life.desk_open_since and (today - life.desk_open_since).days >= 2:
        found.append(Observation(s.id, DESK_OPEN, URGENT, float((today - life.desk_open_since).days), "Caisse restée ouverte", f"Une caisse ouverte le {life.desk_open_since:%d/%m/%Y} n’est toujours pas fermée."))
    return found
