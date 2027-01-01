"""L'argent des caisses jour par jour — vraie PostgreSQL (propriétaire, 31/12/2026).

L'appareil garde l'argent reçu et dépensé jour par jour, puis additionne lui-même les jours de n'importe quelle période,
sans internet. Ce test prouve qu'une somme de jours égale, au franc près, le chiffre des cartes du pilotage et du moteur
de questions pour la même période : encaissements sur plusieurs jours, un remboursement, un fonds, une dépense, deux devises.

    CI=true python ../tools/ci/cash_days_postgres_integration.py
"""
from __future__ import annotations

import sys
import uuid
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import three_roles_postgres_integration as H  # noqa: E402
from three_roles_postgres_integration import actor_for, as_, check, school, sql  # noqa: E402

from edusync.adapters.postgres_recovery_cash import PostgresCashMovements  # noqa: E402


def run(A: dict) -> None:
    print("\n== L'argent des caisses jour par jour = les cartes (31/12/2026)")
    cashier = actor_for("CAISSIER", A["id"])
    today = date.today()
    pupil_enrollment = H.one("SELECT id FROM enrollments WHERE school_id=:s LIMIT 1", s=A["id"])[0]
    fee = uuid.uuid4()
    sql("INSERT INTO fee_types(id,school_id,code,label,periodicity,default_currency,regulatory,enabled) VALUES(:i,:s,:c,'Minerval','MONTHLY','CDF',false,true)",
        i=fee, s=A["id"], c=f"MIN{uuid.uuid4().hex[:4]}")
    payments = []
    for back, amount, currency in ((9, 50000, "CDF"), (4, 30000, "CDF"), (4, 5, "USD"), (1, 20000, "CDF"), (0, 15000, "CDF")):
        desk, charge, pay = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
        sql("INSERT INTO finance_cash_sessions(id,school_id,membership_id,business_date,opened_at,status,closed_at) VALUES(:i,:s,:m,:d,now(),'CLOSED',now())",
            i=desk, s=A["id"], m=cashier.membership_id, d=today - timedelta(days=back))
        sql("""INSERT INTO finance_charges(id,school_id,enrollment_id,label,currency,net_amount,paid_amount,fee_type_id)
               VALUES(:i,:s,:e,'Minerval',:c,:a,:a,:f)""", i=charge, s=A["id"], e=pupil_enrollment, c=currency, a=amount, f=fee)
        sql("""INSERT INTO finance_payments(id,school_id,enrollment_id,cash_session_id,actor_user_id,amount,currency,receipt_number,idempotency_key)
               VALUES(:i,:s,:e,:d,:u,:a,:c,:r,:k)""", i=pay, s=A["id"], e=pupil_enrollment, d=desk, u=cashier.user_id, a=amount, c=currency,
            r=f"CD-{uuid.uuid4().hex[:8]}", k=str(uuid.uuid4()))
        sql("INSERT INTO finance_payment_allocations(school_id,payment_id,charge_id,amount) VALUES(:s,:p,:c,:a)", s=A["id"], p=pay, c=charge, a=amount)
        payments.append((pay, desk, back, amount, currency))
    pay, desk, back, amount, currency = payments[1]           # a partial refund, the same day as the payment
    sql("""INSERT INTO finance_payment_reversals(id,school_id,payment_id,reversal_type,amount,currency,reason,authority,cash_session_id,business_date,performed_by)
           VALUES(:i,:s,:p,'REMBOURSEMENT',10000,'CDF','test','SUPERVISOR',:d,:b,:u)""",
        i=uuid.uuid4(), s=A["id"], p=pay, d=desk, b=today - timedelta(days=back), u=cashier.user_id)
    sql("INSERT INTO finance_cash_expenses(id,school_id,cash_session_id,actor_user_id,label,amount,currency) VALUES(:i,:s,:d,:u,'Craie',2500,'CDF')",
        i=uuid.uuid4(), s=A["id"], d=payments[3][1], u=cashier.user_id)

    manager = actor_for("GESTIONNAIRE", A["id"])
    r = as_(manager).get(f"/api/v1/finance/recovery/cash-days?year_id={A['year']}")
    check("la lecture jour par jour répond au gestionnaire", r.status_code == 200, f"{r.status_code} {r.text[:200]}")
    days = r.json() if r.status_code == 200 else {"received": [], "received_by_fee": [], "expenses": []}
    check("le caissier, qui ne supervise pas les caisses, ne la lit pas", as_(cashier).get("/api/v1/finance/recovery/cash-days").status_code == 403)

    def summed(rows, start, end, **match):
        out: dict[str, Decimal] = {}
        for x in rows:
            if start <= date.fromisoformat(x["day"]) <= end and all(x.get(k) == v for k, v in match.items()):
                out[x["currency"]] = out.get(x["currency"], Decimal(0)) + Decimal(x["amount"])
        return out

    with H.ENGINE.begin() as conn:
        conn.execute(H.text("SELECT set_config('app.current_school_id',:s,true)"), {"s": str(A["id"])})
        cash = PostgresCashMovements(conn, A["id"])
        for start, end, what in ((today - timedelta(days=30), today, "depuis 30 jours"), (today - timedelta(days=5), today - timedelta(days=1), "une période passée"),
                                 (today, today, "aujourd'hui")):
            cards = {c: Decimal(str(v["year"])) for c, v in cash.received(A["year"], end, start).items()}
            device = summed(days["received"], start, end)
            check(f"reçu {what} : la somme des jours = la carte", {k: v for k, v in cards.items() if v} == {k: v for k, v in device.items() if v}, f"{cards} / {device}")
            by_fee = {(x["currency"], x["fee"]): Decimal(str(x["year"])) for x in cash.received_by_fee(A["year"], end, start) if Decimal(str(x["year"]))}
            device_fee = {}
            for x in days["received_by_fee"]:
                if start <= date.fromisoformat(x["day"]) <= end:
                    device_fee[(x["currency"], x["fee"])] = device_fee.get((x["currency"], x["fee"]), Decimal(0)) + Decimal(x["amount"])
            check(f"par frais {what} : la somme des jours = la carte", by_fee == {k: v for k, v in device_fee.items() if v}, f"{by_fee} / {device_fee}")
        spent = cash.expenses(today - timedelta(days=1))
        check("dépenses d'un jour : identiques", {k: Decimal(str(v)) for k, v in spent.items()} == summed(days["expenses"], today - timedelta(days=1), today - timedelta(days=1)), str(spent))


def main() -> int:
    A = school("A")
    run(A)
    H.CLIENT.__exit__(None, None, None)
    fails = [r for r in H.RESULTS if r[0] == "FAIL"]
    print(f"\n{len(H.RESULTS) - len(fails)}/{len(H.RESULTS)} PASS · {len(fails)} FAIL")
    return 1 if fails else 0


if __name__ == "__main__":
    raise SystemExit(main())
