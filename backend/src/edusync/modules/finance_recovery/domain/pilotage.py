"""The executive home: money received today, this week, this month and since the start of the year (owner, 2026-11-08)."""
from __future__ import annotations

from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Any, Iterable, Mapping

CURRENCIES = ("CDF", "USD")
PERIODS = ("today", "week", "month", "year")
CARD = (*PERIODS, "today_receipts", "today_cancellations", "year_history")


def year_money_start(year: Mapping[str, Any], today: date) -> date:
    """« Depuis la rentrée » starts when enrolment opens (owner, 2026-11-15): enrolment money (June paid at enrolment in
    July and August) belongs to the year."""
    return min(year["start_date"], year.get("enrollment_start") or year["start_date"], today)


def week_start(today: date) -> date:
    return today - timedelta(days=today.weekday())


def by_fee_breakdown(rows: Iterable[Mapping[str, Any]]) -> dict[str, dict[str, list[dict[str, str]]]]:
    """{'CDF': {'today': [{'fee':…, 'amount':…}], 'week': …}, 'USD': …} — largest first, zero lines dropped."""
    out: dict = {cur: {k: [] for k in PERIODS} for cur in CURRENCIES}
    for r in rows:
        for k in PERIODS:
            amount = Decimal(str(r[k] or 0)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            if amount != 0 and r["currency"] in out:
                out[r["currency"]][k].append({"fee": r["fee"], "amount": str(amount)})
    for cur in out.values():
        for k in cur:
            cur[k].sort(key=lambda x: -Decimal(x["amount"]))
    return out


def cash_cards(movements: Mapping[str, Mapping[str, Any]], expenses: Mapping[str, Any], by_fee: Mapping[str, Any]) -> dict[str, dict[str, Any]]:
    """The figure reconciles with the cash desks: receipts − cancellations = today. Expenses are NOT deducted from the money
    received (they are in the theoretical balance of the desks)."""
    return {cur: {**{k: str(movements.get(cur, {}).get(k, 0) or 0) for k in CARD}, "today_expenses": str(expenses.get(cur, 0) or 0), "by_fee": by_fee[cur]}
            for cur in CURRENCIES}
