"""The report of the week, the month or the term (owner, 2026-11-19): « Le rapport doit parler comme une vraie personne ».
A letter built only from real figures, for the reader's scope (whole school, or his section), with the money part only for
those who supervise the cash desks."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Any, NamedTuple
from uuid import UUID

from edusync.modules.access.domain.titles import role_title
from edusync.modules.finance_recovery.application.queries import RecoveryQueries
from edusync.modules.finance_recovery.domain import digest as rules
from edusync.modules.finance_recovery.domain.monthly import monthly_total
from edusync.modules.finance_recovery.domain.pilotage import CURRENCIES
from edusync.modules.finance_recovery.ports.recovery import ReaderRoles

ROLE_ORDER = ("PROMOTEUR", "GESTIONNAIRE", "RESPONSABLE_FINANCE", "PREFET_ETUDES", "DIRECTION_SECTION", "DIRECTEUR_ETUDES")
FILE_KIND = {"WEEK": "semaine", "MONTH": "mois", "QUARTER": "trimestre"}


class Letter(NamedTuple):
    year: dict[str, Any]
    digest: rules.Digest
    greeting: str
    classes: list[dict[str, Any]]

    @property
    def signature(self) -> str:
        return f"EduSync — pour {self.digest.school_name}"

    @property
    def file_name(self) -> str:
        return f"rapport_{FILE_KIND[self.digest.kind]}_{self.digest.start.isoformat()}.pdf"


def greeting_of(roles: list[dict[str, Any]]) -> str:
    """The reader is greeted by his most senior role."""
    if not roles:
        return rules.greeting(None, None)
    best = min(roles, key=lambda r: ROLE_ORDER.index(r["code"]) if r["code"] in ROLE_ORDER else 99)
    return rules.greeting(best["civility"], role_title(best["code"], best["kind"], best["label"], best["civility"]))


@dataclass(slots=True)
class DigestQuery:
    recovery: RecoveryQueries
    readers: ReaderRoles
    membership_id: UUID
    supervises_cash: bool

    def __call__(self, kind: str, when: date, currency: str) -> Letter:
        reads, school_id = self.recovery.reads, self.recovery.school_id
        start, end = rules.period_of(kind, when)
        before = rules.previous_period(kind, start)
        year, mine = self.recovery.year(None), self.recovery.visible()
        school = reads.school_identity(school_id)
        cash, attention, other = None, {}, {}
        if mine is None and self.supervises_cash:
            cash, attention = reads.digest_cash(school_id, currency, start, end, *before)
            for cur in CURRENCIES:
                if cur != currency:
                    figures, _ = reads.digest_cash(school_id, cur, start, end, *before)
                    if figures.get("movements"):
                        other[cur] = figures
        total = monthly_total(reads.monthly(school_id, year["id"], currency, scopes=self.recovery.scopes))
        classes = [r for r in reads.scope_summary(school_id, year["id"], currency) if mine is None or r["class_id"] in mine]
        weakest = min((r for r in classes if (r["expected"] or 0) > 0), key=lambda r: r["recovery_rate"], default=None)
        digest = rules.Digest(kind=kind, start=start, end=end, school_name=school.get("name") or "l’école", scope_label=self._scope_label(year, mine),
                              currency=currency, cash=cash, other_cash=other,
                              recovery={"expected": total["expected"], "regularized": total["regularized_total"], "remaining": total["remaining"],
                                        "rate": total["recovery_rate"]},
                              weakest_class={"label": weakest["class_label"], "rate": weakest["recovery_rate"]} if weakest else None,
                              pupils=reads.digest_pupils(school_id, year["id"], start, end, mine), attention=attention)
        return Letter(year, digest, greeting_of(self.readers.roles(self.membership_id)), classes)

    def _scope_label(self, year: dict[str, Any], mine: set[UUID] | None) -> str | None:
        if mine is None:
            return None
        sections = sorted({c["section_label"] for c in self.recovery.reads.classes(self.recovery.school_id, year["id"]) if c["id"] in mine})
        return f"la section {sections[0]}" if len(sections) == 1 else "vos sections"
