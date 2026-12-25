"""Changement de classe et frais (propriétaire, 24 et 25/12/2026) : HP jusqu'en octobre, TCC dès novembre, jamais de recalcul."""
from __future__ import annotations

from datetime import date
from decimal import Decimal as D
from pathlib import Path

from edusync.modules.finance_fee_tracking.domain.class_change import ADD, KEEP, REPRICE, STOP, Moves, Owed, Price, Step, plan, terms

ROOT = Path(__file__).resolve().parents[1]
CHANGE = date(2026, 11, 15)


def owed(i: str, fee: str, period: str | None, due: date | None, settled: int = 0, currency: str = "USD", active: bool = True) -> Owed:
    return Owed(i, fee, period, due, D(settled), currency, active)


def price(i: str, fee: str, period: str, due: date, currency: str = "USD") -> Price:
    return Price(i, fee, period, due, currency)


def month(m: int) -> date:
    return date(2026 if m >= 9 else 2027, m, 1)


def test_the_month_of_the_change_is_already_at_the_new_price():
    old = [owed(f"c{m}", "MINERVAL", f"{m:02d}", month(m), 60 if m in (9, 11) else 0) for m in (9, 10, 11, 12)]
    new = [price(f"t{m}", "MINERVAL", f"{m:02d}", month(m)) for m in (9, 10, 11, 12)]
    assert plan(CHANGE, old, new) == [Step(REPRICE, "c11", "t11"), Step(REPRICE, "c12", "t12")]          # September and October untouched
    assert plan(date(2026, 11, 1), old, new) == plan(date(2026, 11, 30), old, new)


def test_fees_that_only_one_class_has():
    old = [owed("inscription", "INSCRIPTION", "*", date(2026, 9, 1)), owed("jury", "JURY_HP", "*", date(2027, 5, 1)),
           owed("stage", "STAGE_HP", "*", date(2027, 5, 1), 10), owed("libre", "DIVERS", None, None)]
    new = [price("ti", "INSCRIPTION", "*", date(2026, 9, 1)), price("labo", "LABO", "*", date(2027, 1, 1)), price("vieux", "KIT", "*", date(2026, 9, 1))]
    assert plan(CHANGE, old, new) == [Step(STOP, "jury"), Step(KEEP, "stage"), Step(ADD, None, "labo")]


def test_money_received_in_another_currency_is_never_converted():
    new = [price("t11", "MINERVAL", "11", month(11), "CDF"), price("t12", "MINERVAL", "12", month(12), "CDF")]
    old = [owed("c11", "MINERVAL", "11", month(11), 60), owed("c12", "MINERVAL", "12", month(12))]
    assert plan(CHANGE, old, new) == [Step(KEEP, "c11"), Step(REPRICE, "c12", "t12")]


def test_a_fee_stopped_by_a_first_change_comes_back_with_the_class():
    stopped = owed("jury", "JURY_HP", "*", date(2027, 5, 1), active=False)
    assert plan(CHANGE, [stopped], [price("t", "JURY_HP", "*", date(2027, 5, 1))]) == [Step(REPRICE, "jury", "t")]
    assert plan(CHANGE, [stopped], []) == []


def test_tariffs_applied_after_the_change_follow_the_class_of_each_month():
    moves = Moves("HP", ((date(2026, 11, 15), "TCC"), (date(2027, 2, 3), "HP")))
    assert [moves.class_for(month(m)) for m in (9, 10, 11, 12, 1, 2, 6)] == ["HP", "HP", "TCC", "TCC", "TCC", "HP", "HP"]
    assert moves.class_for(None) == "HP" and moves.classes == ["HP", "TCC"] and Moves("HP").class_for(month(6)) == "HP"


def test_what_was_paid_stays_paid():
    assert terms(D(80), D(60)) == (D(80), D(0))              # dearer: the family owes 20
    assert terms(D(60), D(80)) == (D(80), D(20))             # cheaper: 20 become an advance


def test_the_old_block_is_gone_and_a_return_does_not_revive_the_old_class():
    src = (ROOT / "src/edusync/adapters/postgres_schooling.py").read_text(encoding="utf-8")
    assert "Changement de classe bloqué" not in src and "follow_fees(" in src and "ev.event_type<>'CLASS_CHANGE'" in src
