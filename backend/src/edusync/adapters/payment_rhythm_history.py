"""Plan de paiement d'un élève : versements passés et rythme détecté (propriétaire, 07/12/2026).

Une famille reprise de l'ancien système paie déjà « 69 000 FC à chaque passage » depuis septembre. Un versement
(« passage ») est l'argent réellement apporté un jour donné, quelle que soit sa source : reçu de caisse, ligne de reprise
(son montant d'origine, même si EduSync l'a réparti sur deux mois), régularisation hors caisse saisie directement, retenue
sur salaire. Les morceaux d'une même ligne de reprise (même référence) ne sont jamais comptés deux fois.
Pattern : relevé de plan de scolarité (versements passés « payés », puis versements à venir).
"""
from __future__ import annotations

from collections import Counter, defaultdict
from datetime import date
from decimal import Decimal
from typing import Any, Iterable

from sqlalchemy import text

PERIODIC = ("MONTHLY", "PERIODIC", "INSTALLMENT")

_PASSAGES = """
WITH pc AS (SELECT id,enrollment_id,currency FROM finance_charges
             WHERE school_id=:s AND enrollment_id=ANY(CAST(:e AS uuid[])) AND status='ACTIVE'
               AND periodicity IN ('MONTHLY','PERIODIC','INSTALLMENT')),
     refs AS (SELECT DISTINCT l.historical_reference ref FROM financial_history_import_ledger l JOIN pc ON pc.id=l.charge_id
               WHERE l.school_id=:s AND l.historical_reference IS NOT NULL)
SELECT pc.enrollment_id,s.business_date d,sum(a.amount) amount,pc.currency,'CAISSE' kind,p.receipt_number proof
  FROM finance_payment_allocations a JOIN pc ON pc.id=a.charge_id
  JOIN finance_payments p ON p.id=a.payment_id AND p.school_id=a.school_id JOIN finance_cash_sessions s ON s.id=p.cash_session_id
 WHERE a.school_id=:s AND NOT EXISTS (SELECT 1 FROM finance_payment_reversals r WHERE r.payment_id=p.id)
 GROUP BY pc.enrollment_id,s.business_date,pc.currency,p.receipt_number
UNION ALL
SELECT pc.enrollment_id,l.historical_paid_on,l.amount,pc.currency,'REPRISE',coalesce(l.historical_reference,'Reprise')
  FROM financial_history_import_ledger l JOIN pc ON pc.id=l.charge_id
 WHERE l.school_id=:s AND NOT EXISTS (SELECT 1 FROM financial_history_cancellations hx WHERE hx.ledger_id=l.id)
UNION ALL
SELECT pc.enrollment_id,CAST(g.created_at AS date),sum(g.amount),pc.currency,'HORS_CAISSE',coalesce(g.reference,g.reason)
  FROM finance_charge_regularizations g JOIN pc ON pc.id=g.charge_id
 WHERE g.school_id=:s AND g.reverses_id IS NULL
   AND NOT EXISTS (SELECT 1 FROM finance_charge_regularizations gx WHERE gx.reverses_id=g.id)
   AND NOT EXISTS (SELECT 1 FROM financial_history_import_ledger l WHERE l.regularization_id=g.id)
   AND (g.reference IS NULL OR g.reference NOT IN (SELECT ref FROM refs))
 GROUP BY pc.enrollment_id,CAST(g.created_at AS date),pc.currency,coalesce(g.reference,g.reason)
UNION ALL
SELECT pc.enrollment_id,CAST(n.confirmed_at AS date),sum(n.amount),pc.currency,'RETENUE',coalesce(n.reference,n.period_label,'Retenue')
  FROM finance_noncash_settlements n JOIN pc ON pc.id=n.charge_id
 WHERE n.school_id=:s AND NOT EXISTS (SELECT 1 FROM finance_noncash_cancellations x WHERE x.settlement_id=n.id)
 GROUP BY pc.enrollment_id,CAST(n.confirmed_at AS date),pc.currency,coalesce(n.reference,n.period_label,'Retenue')
ORDER BY 2,6"""

_MONTHLY = """SELECT enrollment_id,currency,date_trunc('month',due_date)::date m,sum(net_amount) due
  FROM finance_charges WHERE school_id=:s AND enrollment_id=ANY(CAST(:e AS uuid[])) AND status='ACTIVE'
   AND periodicity IN ('MONTHLY','PERIODIC','INSTALLMENT') AND due_date IS NOT NULL
 GROUP BY enrollment_id,currency,date_trunc('month',due_date)"""


def passages(conn, school_id, enrollment_ids: Iterable) -> dict[str, list[dict[str, Any]]]:
    ids = [str(x) for x in enrollment_ids]
    out: dict[str, list[dict[str, Any]]] = defaultdict(list)
    if not ids:
        return out
    # one passage = all the money brought on one day (a normal month often arrives as two lines: tuition + linked fee)
    day: dict[tuple[str, str, str], dict[str, Any]] = {}
    for r in conn.execute(text(_PASSAGES), {"s": str(school_id), "e": ids}).mappings():
        if r["d"] is None:
            continue
        k = (str(r["enrollment_id"]), str(r["d"]), r["currency"])
        cur = day.setdefault(k, {"date": str(r["d"]), "amount": Decimal(0), "currency": r["currency"], "kinds": []})
        cur["amount"] += Decimal(r["amount"])
        if r["kind"] not in cur["kinds"]:
            cur["kinds"].append(r["kind"])
    for (eid, _, _), v in sorted(day.items(), key=lambda kv: (kv[0][0], kv[0][1], kv[0][2])):
        out[eid].append({"date": v["date"], "amount": str(v["amount"].quantize(Decimal("0.01"))), "currency": v["currency"],
                         "kind": v["kinds"][0] if len(v["kinds"]) == 1 else "MIXTE"})
    return out


def monthly_dues(conn, school_id, enrollment_ids: Iterable) -> dict[tuple[str, str], Decimal]:
    """The usual amount of one month (linked fees of a month added), per pupil and currency: the most frequent."""
    ids = [str(x) for x in enrollment_ids]
    per: dict[tuple[str, str], Counter] = defaultdict(Counter)
    if ids:
        for r in conn.execute(text(_MONTHLY), {"s": str(school_id), "e": ids}).mappings():
            per[(str(r["enrollment_id"]), r["currency"])][Decimal(r["due"])] += 1
    return {k: c.most_common(1)[0][0] for k, c in per.items() if c}


def detect(passage_list: list[dict[str, Any]], monthly: dict[str, Decimal]) -> dict[str, Any] | None:
    """A family rhythm: at least two passages of the same amount that is not the normal monthly amount (nor a multiple of
    it — paying two months at once is not a plan). The most frequent amount wins, then the most recent."""
    seen: dict[tuple[str, Decimal], list[str]] = defaultdict(list)
    for p in passage_list:
        amount, cur = Decimal(p["amount"]), p["currency"]
        fee = monthly.get(cur)
        if amount <= 0 or (fee and fee > 0 and amount % fee == 0):
            continue
        seen[(cur, amount)].append(p["date"])
    best = [(len(d), max(d), k, d) for k, d in seen.items() if len(d) >= 2]
    if not best:
        return None
    _, _, (cur, amount), dates = max(best)
    dates = sorted(dates)
    return {"amount": str(amount), "currency": cur, "start_month": dates[0][:7], "dates": dates}


def month_start(ym: str | None) -> date | None:
    return date.fromisoformat(ym + "-01") if ym else None
