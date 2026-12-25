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


def daily_tasks(caps: set[str], *, calls_a_class: bool, follows_payments: bool) -> list[DailyTask]:
    """calls_a_class: titular, or replacing one today. follows_payments: the school opened « who is in order » to him."""
    if "pedagogy.conduct.report" not in caps or "finance.checkout.collect" in caps:
        return []
    leads, teaches = "pedagogy.grades.read" in caps, "pedagogy.teaching.own.read" in caps
    follows_calls = "pedagogy.attendance.read" in caps
    has = {CALL: follows_calls or (calls_a_class and "pedagogy.attendance.take" in caps),
           GRADES: leads or teaches, BULLETINS: leads or teaches, CONDUCT: True,
           PAYMENTS: follows_payments or "finance.recovery.monthly.read" in caps}
    labels = {CALL: "Appel" if "pedagogy.attendance.take" in caps else "Présences", GRADES: "Cotes", PAYMENTS: "En ordre",
              CONDUCT: "Conduite", BULLETINS: "Bulletins"}
    order = [k for k in (LEADER if leads else TEACHER if teaches else DISCIPLINE) if has[k]]
    return [DailyTask(k, labels[k], i < PLACES and k != BULLETINS) for i, k in enumerate(order)]       # end of a period: in the menu
