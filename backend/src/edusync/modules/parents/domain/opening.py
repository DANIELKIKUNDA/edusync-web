"""What a school opens to its parents. Pure."""
from __future__ import annotations

from dataclasses import dataclass

FREE, PAID_MONTHS = "FREE", "PAID_MONTHS"


@dataclass(frozen=True, slots=True)
class Opening:
    payments: bool = True
    bulletins: bool = True
    attendance: bool = True
    conduct: bool = True
    bulletin_rule: str = FREE

    def with_modules(self, *, finance: bool, pedagogy: bool) -> "Opening":
        """A part the school did not take is never shown, and never blocks a bulletin."""
        return Opening(self.payments and finance, self.bulletins and pedagogy, self.attendance and pedagogy, self.conduct and pedagogy,
                       self.bulletin_rule if finance else FREE)


def check_rule(rule: str) -> str:
    if rule not in (FREE, PAID_MONTHS):
        raise ValueError("Choix inconnu pour le bulletin.")
    return rule
