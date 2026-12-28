"""What a school opens to its parents. Pure."""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

FREE, PAID_MONTHS = "FREE", "PAID_MONTHS"


class Closed(PermissionError):
    def __init__(self):
        super().__init__("L’école n’a pas ouvert cette partie aux parents.")


class KeptBack(PermissionError):
    """The school shows the results once the past months are paid."""
    def __init__(self, months: list[str]):
        super().__init__(f"L’école montre les résultats quand les mois passés sont payés. Il reste à payer : {', '.join(months)}.")


def check_open(door: bool) -> None:
    if not door:
        raise Closed


@dataclass(frozen=True, slots=True)
class Opening:
    payments: bool = True
    bulletins: bool = True
    attendance: bool = True
    conduct: bool = True
    homework: bool = True
    bulletin_rule: str = FREE

    def with_modules(self, *, finance: bool, pedagogy: bool) -> "Opening":
        """A part the school did not take is never shown, and never blocks a bulletin."""
        return Opening(self.payments and finance, self.bulletins and pedagogy, self.attendance and pedagogy, self.conduct and pedagogy, self.homework and pedagogy,
                       self.bulletin_rule if finance else FREE)

    def results_kept_for(self, late_months: Callable[[], list[str]]) -> list[str]:
        """The past months to pay before the results are shown; empty = shown. It opens by itself once they are paid."""
        return late_months() if self.bulletin_rule == PAID_MONTHS else []


def check_rule(rule: str) -> str:
    if rule not in (FREE, PAID_MONTHS):
        raise ValueError("Choix inconnu pour le bulletin.")
    return rule
