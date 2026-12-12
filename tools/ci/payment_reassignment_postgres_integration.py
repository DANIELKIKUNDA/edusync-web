"""« Corriger l'élève d'un paiement » — real PostgreSQL (owner, 2026-12-12: 4 payments of other pupils recorded on one child;
the money of that day already handed over). Same date, same cash session, same amount: the day's totals never move.

    python tools/local/isolated_db.py env <db> -- ../.venv/Scripts/python.exe ../tools/ci/payment_reassignment_postgres_integration.py
"""
from __future__ import annotations

import sys
import uuid
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from three_roles_postgres_integration import CLIENT, RESULTS, actor_for, as_, check, school, sql  # noqa: E402
from pedagogy_referential_postgres_integration import school_class  # noqa: E402
from pedagogy_results_postgres_integration import pupil  # noqa: E402


def run() -> None:
    print("\n== Corriger l'élève d'un paiement — date et caisse inchangées (12/12/2026)")
    A = school("A")
    cashier, other = actor_for("CAISSIER", A["id"]), actor_for("CAISSIER", A["id"])
    manager = actor_for("GESTIONNAIRE", A["id"], extra={"finance.payments.reassign"})
    h = school_class(A, "SECONDAIRE", "1re CG P", "H1", "CG")
    kids = {n: pupil(A, h, n, "F") for n in ("KALALA", "BANZE", "MUJINGA")}
    enr = {n: str(sql("SELECT id FROM enrollments WHERE student_id=:s", s=k).scalar_one()) for n, k in kids.items()}
    ch = {}
    for n in kids:
        for month, order in (("Septembre", 1), ("Octobre", 2), ("Novembre", 3)):
            cid = uuid.uuid4(); ch[(n, month)] = str(cid)
            sql("""INSERT INTO finance_charges(id,school_id,enrollment_id,label,currency,net_amount,periodicity,period_label,period_order,due_date)
                   VALUES(:i,:s,:e,:l,'CDF',60000,'MONTHLY',:m,:o,'2026-10-30')""", i=cid, s=A["id"], e=enr[n], l=f"Minerval — {month}", m=month, o=order)
    session = uuid.uuid4()
    sql("INSERT INTO finance_cash_sessions(id,school_id,membership_id,business_date) VALUES(:i,:s,:m,'2026-12-01')", i=session, s=A["id"], m=cashier.membership_id)
    pays = []
    for k, charge in enumerate((ch[("KALALA", "Septembre")], ch[("KALALA", "Octobre")], ch[("BANZE", "Septembre")])):
        pid = uuid.uuid4(); pays.append(str(pid))
        target = enr["KALALA"]                              # the mistake: every payment recorded on KALALA
        charge = ch[("KALALA", "Septembre")] if k == 0 else ch[("KALALA", "Octobre")] if k == 1 else ch[("KALALA", "Novembre")]
        sql("""INSERT INTO finance_payments(id,school_id,enrollment_id,cash_session_id,actor_user_id,amount,currency,receipt_number,idempotency_key,created_at)
               VALUES(:i,:s,:e,:cs,:u,:a,'CDF',:r,:k,'2026-12-01 09:1%s:00+01')""" % k, i=pid, s=A["id"], e=target, cs=session, u=cashier.user_id,
            a=60000 if k < 2 else 30000, r=f"REC-T-{k}", k=f"t-{pid}")
        sql("INSERT INTO finance_payment_allocations(school_id,payment_id,charge_id,amount) VALUES(:s,:p,:c,:a)", s=A["id"], p=pid, c=charge, a=60000 if k < 2 else 30000)
        sql("UPDATE finance_charges SET paid_amount=paid_amount+:a WHERE id=:c", a=60000 if k < 2 else 30000, c=charge)
    total = lambda: sql("""SELECT coalesce(sum(p.amount),0) - coalesce((SELECT sum(r.amount) FROM finance_payment_reversals r JOIN finance_payments x ON x.id=r.payment_id
                            WHERE x.cash_session_id=:cs),0) FROM finance_payments p WHERE p.cash_session_id=:cs""", cs=session).scalar_one()
    before = total()
    sql("UPDATE finance_cash_sessions SET status='CLOSED', closed_at=now() WHERE id=:i", i=session)     # the day is closed and handed over

    body = {"to_enrollment_id": enr["BANZE"], "charge_ids": [ch[("BANZE", "Septembre")]], "reason": "Paiement de BANZE enregistré sur KALALA"}
    check("une autre caissière ne corrige pas ce paiement", as_(other).post(f"/api/v1/finance/cash/payments/{pays[1]}/reassign", json=body).status_code == 403)
    check("sans motif : refusé", as_(cashier).post(f"/api/v1/finance/cash/payments/{pays[1]}/reassign", json={**body, "reason": "x"}).status_code == 422)
    r = as_(cashier).post(f"/api/v1/finance/cash/payments/{pays[1]}/reassign", json=body)
    out = r.json() if r.status_code == 200 else {}
    check("la caissière corrige son paiement, même sur une journée clôturée", r.status_code == 200 and out["new_receipt"] != out["old_receipt"], (r.status_code, r.text[:200]))
    if r.status_code != 200:
        return
    new = sql("SELECT cash_session_id, created_at, amount, enrollment_id, actor_user_id FROM finance_payments WHERE id=:i", i=out["new_payment_id"]).one()
    old = sql("SELECT cash_session_id, created_at FROM finance_payments WHERE id=:i", i=pays[1]).one()
    check("le nouveau paiement : même caisse, même heure, même montant, même caissière",
          new[0] == old[0] and new[1] == old[1] and new[2] == Decimal("60000") and str(new[3]) == enr["BANZE"] and str(new[4]) == str(cashier.user_id))
    check("les totaux de la journée n'ont pas bougé d'un franc", total() == before, (before, total()))
    paid = lambda n, m: sql("SELECT paid_amount FROM finance_charges WHERE id=:c", c=ch[(n, m)]).scalar_one()
    check("KALALA retrouve sa vraie situation (octobre de nouveau à payer)", paid("KALALA", "Octobre") == Decimal("0"), paid("KALALA", "Octobre"))
    check("BANZE a son septembre payé", paid("BANZE", "Septembre") == Decimal("60000"))
    check("corriger deux fois le même paiement : refusé", as_(cashier).post(f"/api/v1/finance/cash/payments/{pays[1]}/reassign", json=body).status_code == 409)
    big = as_(cashier).post(f"/api/v1/finance/cash/payments/{pays[0]}/reassign", json={**body, "charge_ids": [ch[("BANZE", "Septembre")]], "reason": "Essai sur un frais déjà payé"})
    check("le paiement dépasse ce que doit l'élève pour ces frais : refusé", big.status_code == 409, big.text[:160])
    g = as_(manager).post(f"/api/v1/finance/cash/payments/{pays[2]}/reassign",
                          json={"to_enrollment_id": enr["MUJINGA"], "charge_ids": [ch[("MUJINGA", "Septembre")]], "reason": "Paiement de MUJINGA enregistré sur KALALA"})
    check("le gestionnaire (droit superviseur) corrige le paiement d'une caissière", g.status_code == 200, g.text[:160])
    check("les totaux de la journée toujours inchangés", total() == before)
    n = sql("SELECT count(*) FROM audit_events WHERE school_id=:s AND action='PAYMENT_REASSIGNED'", s=A["id"]).scalar_one()
    check("chaque correction est tracée", n == 2, n)


def main() -> int:
    run()
    CLIENT.__exit__(None, None, None)
    fails = [r for r in RESULTS if r[0] == "FAIL"]
    print(f"\n{len(RESULTS) - len(fails)}/{len(RESULTS)} PASS · {len(fails)} FAIL")
    return 1 if fails else 0


if __name__ == "__main__":
    raise SystemExit(main())
