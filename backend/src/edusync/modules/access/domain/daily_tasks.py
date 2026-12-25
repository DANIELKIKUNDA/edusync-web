"""The phone's bottom bar follows the DAILY WORK, not the modules (owner, 2026-12-25: « je ne veux pas que les modules soient
donnés en globalité… ce qu'il utilise régulièrement doit être là, les autres, on va les chercher dans les menus »).

Accueil and « Moi » are always there: three places remain (five buttons at most on a phone). The rest stays in the menu.
Whoever works at the cash desk keeps the desk's bar; the administrator and the promoteur keep their modules.
"""
from __future__ import annotations

from dataclasses import dataclass

PLACES = 3
CALL, GRADES, PAYMENTS, CONDUCT, BULLETINS = "call", "grades", "payments", "conduct", "bulletins"
# The first ones that the member really has take the places.
LEADER = (PAYMENTS, CALL, GRADES, CONDUCT, BULLETINS)          # préfet, direction of a section, directeur des études
TEACHER = (CALL, GRADES, PAYMENTS, CONDUCT, BULLETINS)
DISCIPLINE = (CALL, CONDUCT, PAYMENTS)


@dataclass(frozen=True, slots=True)
class DailyTask:
    key: str
    label: str
    in_bar: bool
    target: str = ""        # payments only: the screen that matches what the school opened


def payments_access(caps: set[str], *, follows_payments: bool) -> tuple[str, str] | None:
    """(screen, button). Full finance: « Qui n'a pas payé ? » (owner, 2026-11-30), or the recovery without that list if the
    school closed it. Partial access: the payments of his classes, cut to the level the school chose."""
    if "finance.recovery.monthly.read" in caps:
        return ("unpaid", "Impayés") if "finance.recovery.tab.unpaid" in caps else ("recovery", "Recouvrement")
    return ("standing", "Paiements") if follows_payments else None


def daily_tasks(caps: set[str], *, calls_a_class: bool, follows_payments: bool) -> list[DailyTask]:
    """calls_a_class: titular, or replacing one today. follows_payments: the school opened the payments of some classes to him."""
    if "pedagogy.conduct.report" not in caps or "finance.checkout.collect" in caps:
        return []
    leads, teaches = "pedagogy.grades.read" in caps, "pedagogy.teaching.own.read" in caps
    follows_calls = "pedagogy.attendance.read" in caps
    payments = payments_access(caps, follows_payments=follows_payments)
    has = {CALL: follows_calls or (calls_a_class and "pedagogy.attendance.take" in caps),
           GRADES: leads or teaches, BULLETINS: leads or teaches, CONDUCT: True,
           PAYMENTS: payments is not None}
    labels = {CALL: "Appel" if "pedagogy.attendance.take" in caps else "Présences", GRADES: "Cotes", PAYMENTS: payments[1] if payments else "",
              CONDUCT: "Conduite", BULLETINS: "Bulletins"}
    order = [k for k in (LEADER if leads else TEACHER if teaches else DISCIPLINE) if has[k]]
    return [DailyTask(k, labels[k], i < PLACES and k != BULLETINS, payments[0] if payments and k == PAYMENTS else "")
            for i, k in enumerate(order)]       # end of a period: in the menu
