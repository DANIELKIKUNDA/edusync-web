"""File des reçus qui ne diminue pas — vraie API HTTP + vraie PostgreSQL (propriétaire, 01/12/2026).

« La file d'attente ne diminue pas même lorsqu'on imprime » : les reçus imprimés par le navigateur restaient « À imprimer ».
Ce test vérifie l'onglet « Envoyés » (refusé avant), le nombre de reçus des jours passés encore en attente, et leur
classement en un geste dans « Envoyés » (jamais « Imprimés »), limité aux reçus du caissier, tracé, sans double effet.

    python tools/local/isolated_db.py env <db> -- ../.venv/Scripts/python.exe ../tools/ci/receipt_queue_postgres_integration.py
"""
from __future__ import annotations

import sys
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import three_roles_postgres_integration as H  # noqa: E402
from three_roles_postgres_integration import RUN, actor_for, as_, check, key, one, school, sql  # noqa: E402

PRINT = {"finance.receipts.read", "finance.receipts.print"}


def payments(A: dict, actor, n: int) -> list[uuid.UUID]:
    sid = A["id"]
    cash = uuid.uuid4()
    sql("INSERT INTO finance_cash_sessions(id,school_id,membership_id) VALUES(:i,:s,:m)", i=cash, s=sid, m=actor.membership_id)
    out = []
    for _ in range(n):
        p = uuid.uuid4()
        sql("""INSERT INTO finance_payments(id,school_id,enrollment_id,cash_session_id,actor_user_id,amount,currency,receipt_number,idempotency_key)
               VALUES(:i,:s,:e,:c,:u,1000,'CDF',:r,:k)""", i=p, s=sid, e=A["enrollment"], c=cash, u=actor.user_id, r=f"RQ-{p.hex[:10]}", k=f"RQ-{p.hex}")
        out.append(p)
    return out


def run(A: dict) -> None:
    print("\n== File des reçus : « Envoyés », reçus des jours passés (01/12/2026)")
    st, fam, enr = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    sql("INSERT INTO families(id,school_id,code,display_name) VALUES(:i,:s,:c,'Famille RQ')", i=fam, s=A["id"], c=f"F-RQ-{RUN}")
    sql("INSERT INTO students(id,school_id,family_id,matricule,last_name,middle_name,first_name) VALUES(:i,:s,:f,:m,'RQ','TEST','Élève')", i=st, s=A["id"], f=fam, m=f"M-RQ-{RUN}")
    sql("INSERT INTO enrollments(id,school_id,student_id,academic_year_id,class_id,status) VALUES(:i,:s,:st,:y,:c,'VALIDATED')", i=enr, s=A["id"], st=st, y=A["year"], c=A["classes"]["PRIMAIRE"])
    A["enrollment"] = enr
    cashier = actor_for("CAISSIER", A["id"], extra=PRINT, drop={"finance.cash.other.read"})
    other = actor_for("CAISSIER", A["id"], extra=PRINT, drop={"finance.cash.other.read"})
    old1, old2, today = payments(A, cashier, 3)
    (other_old,) = payments(A, other, 1)
    for p in (old1, old2, other_old):
        sql("UPDATE finance_receipt_print_jobs SET queued_at=now() - interval '2 days' WHERE payment_id=:p", p=p)
    status = lambda p: one("SELECT status FROM finance_receipt_print_jobs WHERE payment_id=:p", p=p)[0]

    c = as_(cashier)
    r = c.get("/api/v1/finance/checkout/receipt-queue?status=SUBMITTED")
    check("l'onglet « Envoyés » s'ouvre (il était refusé)", r.status_code == 200, f"{r.status_code} {r.text[:120]}")
    r = c.get("/api/v1/finance/checkout/receipt-queue")
    d = r.json() if r.status_code == 200 else {}
    check("le caissier voit ses 2 reçus des jours passés encore en attente", d.get("older_pending") == 2 and d["counts"]["PENDING"] == 3, str(d.get("older_pending")) + " " + str(d.get("counts")))

    r = c.post("/api/v1/finance/checkout/receipt-queue/clear-older", headers=key())
    check("en un geste, ses 2 anciens reçus passent dans « Envoyés »", r.status_code == 200 and r.json().get("moved") == 2, f"{r.status_code} {r.text[:150]}")
    check("jamais « Imprimés » : les anciens sont « Envoyés », celui du jour reste « À imprimer »",
          (status(old1), status(old2), status(today)) == ("SUBMITTED", "SUBMITTED", "PENDING"), f"{status(old1)} {status(old2)} {status(today)}")
    check("aucune copie imprimée n'est inventée", one("SELECT count(*) FROM finance_receipt_prints WHERE payment_id IN (:a,:b)", a=old1, b=old2)[0] == 0
          if one("SELECT to_regclass('finance_receipt_prints')")[0] else True)
    check("le reçu d'un autre caissier n'est pas touché", status(other_old) == "PENDING", status(other_old))
    d = c.get("/api/v1/finance/checkout/receipt-queue").json()
    check("le compteur descend aux reçus du jour", d["counts"]["PENDING"] == 1 and d["older_pending"] == 0, str(d["counts"]))
    r = c.post("/api/v1/finance/checkout/receipt-queue/clear-older", headers=key())
    check("un 2e geste ne change rien", r.status_code == 200 and r.json().get("moved") == 0, r.text[:120])
    n = one("SELECT count(*) FROM audit_events WHERE school_id=:s AND action='FINANCE_RECEIPT_QUEUE_CLEARED'", s=A["id"])[0]
    check("le classement est tracé une fois dans l'audit", n == 1, str(n))
    r = c.post(f"/api/v1/finance/checkout/receipt-queue/{old1}/status", json={"status": "PRINTED"}, headers=key())
    check("un reçu « Envoyé » peut encore être confirmé imprimé", r.status_code == 200 and status(old1) == "PRINTED", f"{r.status_code} {r.text[:120]}")

    reader = as_(actor_for("CAISSIER", A["id"], extra={"finance.receipts.read"}, drop={"finance.receipts.print"}))
    r = reader.post("/api/v1/finance/checkout/receipt-queue/clear-older", headers=key())
    check("sans le droit d'imprimer, pas de classement", r.status_code == 403, f"{r.status_code}")


def main() -> int:
    A = school("A")
    run(A)
    H.CLIENT.__exit__(None, None, None)
    fails = [r for r in H.RESULTS if r[0] == "FAIL"]
    print(f"\n{len(H.RESULTS) - len(fails)}/{len(H.RESULTS)} PASS · {len(fails)} FAIL")
    return 1 if fails else 0


if __name__ == "__main__":
    raise SystemExit(main())
