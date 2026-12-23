"""« Les familles à contacter en premier » (owner, 2026-12-23): one line per family, every child together, with the amount,
the months and the reason. Pure: facts in, lists out. The agent never touches the money and never writes to a parent.

A family is left alone while a promise runs, on the day it was already tried, or when all it owes is covered (a fee put
off, a payment plan that is followed, a salary deduction or somebody else who pays)."""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from typing import Any, Iterable, Mapping

PROMISE, UNREACHABLE, DISPUTE = "PROMISE", "UNREACHABLE", "DISPUTE"
OUTCOMES = (PROMISE, UNREACHABLE, DISPUTE)
MAX_PROMISE_DAYS = 120
PERIODIC = ("MONTHLY", "PERIODIC", "INSTALLMENT")          # what a payment plan covers
ZERO = Decimal(0)


@dataclass(frozen=True, slots=True)
class Answer:
    outcome: str
    answered_on: date
    promised_on: date | None = None
    note: str | None = None
    by: str | None = None

    @classmethod
    def of(cls, outcome: str, answered_on: date, promised_on: date | None, note: str | None) -> Answer:
        note = " ".join((note or "").split()) or None
        if outcome not in OUTCOMES:
            raise ValueError("Réponse inconnue")
        if outcome == PROMISE:
            if promised_on is None:
                raise ValueError("Indiquez la date promise par la famille")
            if promised_on < answered_on:
                raise ValueError("La date promise doit être aujourd’hui ou plus tard")
            if promised_on > answered_on + timedelta(days=MAX_PROMISE_DAYS):
                raise ValueError("La date promise est trop lointaine : utilisez plutôt un plan de paiement")
        elif promised_on is not None:
            raise ValueError("Une date ne se note que pour une promesse")
        if outcome == DISPUTE and note is None:
            raise ValueError("Écrivez en quelques mots ce que la famille conteste")
        return cls(outcome, answered_on, promised_on, note)


@dataclass(frozen=True, slots=True)
class Plan:
    """The fixed amount a pupil's family brings at each visit."""
    amount: Decimal
    currency: str
    until: date | None
    since: date

    def followed(self, visits: Iterable[Mapping[str, Any]], today: date) -> bool:
        """A visit of the agreed amount since the first day of last month; a plan made in that time has its chance."""
        if self.until and today > last_day(self.until):
            return False
        start = (today.replace(day=1) - timedelta(days=1)).replace(day=1)
        return self.since >= start or any(v["currency"] == self.currency and Decimal(v["amount"]) >= self.amount
                                          and date.fromisoformat(str(v["date"])[:10]) >= start for v in visits)


def last_day(month: date) -> date:
    return (month.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)


def _d(v: Any) -> Decimal:
    return Decimal(str(v or 0))


def owed(row: Mapping[str, Any]) -> Decimal:
    """Same rule as « Qui n'a pas payé ? »."""
    net = _d(row["net"])
    return max(net - min(_d(row.get("paid")) + _d(row.get("advance")) + _d(row.get("outside")), net), ZERO)


def _short(day: date) -> str:
    return f"{day:%d/%m}"


def _state(answer: Answer | None, last_paid: date | None, today: date) -> tuple[str, str | None, bool]:
    """(list, what to say about the last answer, promise broken)"""
    if answer is None:
        return "call", None, False
    day = _short(answer.answered_on)
    paid_since = last_paid is not None and (last_paid > answer.answered_on or last_paid == answer.promised_on)
    if answer.outcome == PROMISE:
        if answer.promised_on >= today:
            return "waiting", f"A promis de payer le {_short(answer.promised_on)}", False
        if paid_since:
            return "call", f"A payé une partie depuis sa promesse du {day}", False
        return "call", f"Promesse non tenue : devait payer le {_short(answer.promised_on)}", True
    if answer.outcome == UNREACHABLE:
        return ("tried", "Injoignable aujourd’hui : à rappeler demain", False) if answer.answered_on >= today else ("call", f"Injoignable le {day} : à rappeler", False)
    return ("call", f"Contestait le {day}, a payé depuis", False) if paid_since else ("dispute", f"Conteste depuis le {day} : {answer.note}", False)


def sort_out(rows: Iterable[Mapping[str, Any]], *, answers: Mapping[str, Answer], last_paid: Mapping[str, date], plans: Mapping[str, Plan],
             visits: Mapping[str, list[Mapping[str, Any]]], covered: set[str], elsewhere: set[str], today: date) -> dict[str, list[dict[str, Any]]]:
    """`rows`: one per fee already due. `covered`: fees put off or paid by somebody else. `elsewhere`: pupils whose fees are
    taken from a salary."""
    followed = {e for e, plan in plans.items() if plan.followed(visits.get(e, ()), today)}
    families: dict[str, dict[str, Any]] = {}
    came: dict[str, date] = {}                      # last payment of the family, also for a child who owes nothing any more
    for r in rows:
        left, pupil, family = owed(r), str(r["enrollment_id"]), str(r["family_id"])
        if pupil in last_paid:
            came[family] = max(last_paid[pupil], came.get(family, date.min))
        if left <= 0 or str(r["charge_id"]) in covered or str(r["student_id"]) in elsewhere or (pupil in followed and r["periodicity"] in PERIODIC):
            continue
        f = families.setdefault(family, {"row": r, "amounts": defaultdict(lambda: ZERO), "months": {}, "others": set(), "children": {}})
        f["amounts"][r["currency"]] += left
        if r["periodicity"] == "MONTHLY" and r.get("period_order") is not None:
            f["months"][r["period_order"]] = r["period_label"]
        else:
            f["others"].add(r["fee_label"])
        child = f["children"].setdefault(pupil, {"student_id": str(r["student_id"]), "name": r["student_name"], "class_label": r["class_label"],
                                                 "plan_broken": pupil in plans and pupil not in followed, "owes": {}, "amounts": defaultdict(lambda: ZERO)})
        child["amounts"][r["currency"]] += left
        monthly = r["periodicity"] == "MONTHLY" and r.get("period_order") is not None
        child["owes"][(0, r["period_order"], "") if monthly else (1, 0, r["fee_label"])] = r["period_label"].lower() if monthly else r["fee_label"]
    out: dict[str, list[dict[str, Any]]] = {"call": [], "waiting": [], "tried": [], "dispute": []}
    for key, f in families.items():
        paid, answer = came.get(key), answers.get(key)
        where, said, broken = _state(answer, paid, today)
        months = [f["months"][k] for k in sorted(f["months"])]
        reasons = [said] if said else []
        if any(c["plan_broken"] for c in f["children"].values()):
            reasons.append("Plan de paiement non suivi")
        if months:
            reasons.append(f"{len(months)} mois en retard : {', '.join(months)}")
        if f["others"]:
            reasons.append(f"Non réglé : {', '.join(sorted(f['others']))}")
        row = f["row"]
        out[where].append({"family_id": key, "family_name": row.get("family_name") or "", "contact_name": row.get("contact_name") or "",
                           "contact_phone": row.get("contact_phone") or "", "months_late": len(months), "promise_broken": broken, "reasons": reasons,
                           "amounts": [{"currency": c, "remaining": str(f["amounts"][c])} for c in sorted(f["amounts"])],
                           "last_paid_on": paid.isoformat() if paid else None,
                           "children": sorted(({"student_id": c["student_id"], "name": c["name"], "class_label": c["class_label"], "owes": [c["owes"][k] for k in sorted(c["owes"])],
                                                "amounts": [{"currency": k, "remaining": str(c["amounts"][k])} for k in sorted(c["amounts"])]} for c in f["children"].values()),
                                              key=lambda c: c["name"].upper()),
                           "answer": answer and {"outcome": answer.outcome, "answered_on": answer.answered_on.isoformat(), "note": answer.note, "by": answer.by,
                                                 "promised_on": answer.promised_on.isoformat() if answer.promised_on else None}})
    amount = lambda f, c: next((Decimal(a["remaining"]) for a in f["amounts"] if a["currency"] == c), ZERO)   # noqa: E731
    for name, items in out.items():
        items.sort(key=lambda f: (not f["promise_broken"], -f["months_late"], -amount(f, "USD"), -amount(f, "CDF"), f["family_name"].upper(), f["family_id"]))
    out["waiting"].sort(key=lambda f: f["answer"]["promised_on"])
    return out
