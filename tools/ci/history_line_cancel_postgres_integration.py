"""Annuler UNE ligne de reprise — vraie API HTTP + vraie PostgreSQL (propriétaire, 01/12/2026, Riziki).

L'octobre d'un enfant avait été repris sur son frère. Un lot exécuté ne s'annule pas ; la ligne seule s'annule
maintenant par un responsable, avec un motif : contre-écriture négative (le mois redevient dû partout), ligne gardée et
marquée « Annulé », trace dans l'audit, jamais deux fois, jamais par un simple caissier.

    python tools/local/isolated_db.py env <db> -- ../.venv/Scripts/python.exe ../tools/ci/history_line_cancel_postgres_integration.py
"""
from __future__ import annotations

import sys
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import three_roles_postgres_integration as H  # noqa: E402
from three_roles_postgres_integration import RUN, actor_for, as_, check, key, one, school, sql  # noqa: E402

SUP = "finance.payments.reverse.supervisor"
READ = {SUP, "finance.reports.read", "students.account.read", "finance.checkout.read"}


def fixture(A: dict) -> dict:
    sid, y = A["id"], A["year"]
    fam, st, enr, fee, ch = (uuid.uuid4() for _ in range(5))
    sql("INSERT INTO families(id,school_id,code,display_name) VALUES(:i,:s,:c,'Famille TEST')", i=fam, s=sid, c=f"F-REPRISE-{RUN}")
    sql("""INSERT INTO students(id,school_id,family_id,matricule,last_name,middle_name,first_name,gender)
           VALUES(:i,:s,:f,:m,'REPRISE','TEST','Élève','M')""", i=st, s=sid, f=fam, m=f"M-REPRISE-{RUN}")
    sql("INSERT INTO enrollments(id,school_id,student_id,academic_year_id,class_id,status,enrolled_on) VALUES(:i,:s,:st,:y,:c,'VALIDATED','2026-08-31')",
        i=enr, s=sid, st=st, y=y, c=A["classes"]["PRIMAIRE"])
    sql("INSERT INTO fee_types(id,school_id,code,label,periodicity,default_currency,regulatory,enabled) VALUES(:i,:s,'MINERVAL','Minerval','MONTHLY','CDF',false,true)", i=fee, s=sid)
    sql("""INSERT INTO finance_charges(id,school_id,enrollment_id,label,currency,net_amount,paid_amount,periodicity,period_label,period_order,due_date,fee_type_id)
           VALUES(:i,:s,:e,'Octobre','CDF',55000,0,'MONTHLY','Octobre',2,'2026-10-31',:f)""", i=ch, s=sid, e=enr, f=fee)
    uid = uuid.uuid4()
    sql("INSERT INTO users(id,email,full_name,password_hash,active,version) VALUES(:i,:e,'Reprise','x',true,1)", i=uid, e=f"reprise-{uid.hex[:8]}@example.test")
    bat, row, reg, led = (uuid.uuid4() for _ in range(4))
    sql("""INSERT INTO financial_history_import_batches(id,school_id,filename,source_format,status,total_rows,valid_rows,created_by,executed_at)
           VALUES(:i,:s,'lot1.xlsx','XLSX','EXECUTED',1,1,:u,now())""", i=bat, s=sid, u=uid)
    sql("""INSERT INTO financial_history_import_rows(id,school_id,batch_id,row_number,payload,status)
           VALUES(:i,:s,:b,6,'{}'::jsonb,'IMPORTED')""", i=row, s=sid, b=bat)
    sql("""INSERT INTO finance_charge_regularizations(id,school_id,charge_id,amount,reason,reference,actor_user_id,created_at)
           VALUES(:i,:s,:c,55000,'Reprise historique','RIZ-OCTOBRE',:u,'2026-11-13')""", i=reg, s=sid, c=ch, u=uid)
    sql("""INSERT INTO financial_history_import_ledger(id,school_id,batch_id,row_id,charge_id,regularization_id,historical_paid_on,historical_reference,amount,currency)
           VALUES(:i,:s,:b,:r,:c,:g,'2026-11-13','RIZ-OCTOBRE',55000,'CDF')""", i=led, s=sid, b=bat, r=row, c=ch, g=reg)
    return {"student": st, "enr": enr, "charge": ch, "ledger": led, "reg": reg, "uid": uid}


def run(A: dict) -> None:
    print("\n== Annuler une ligne de reprise (01/12/2026)")
    F = fixture(A)
    outside = lambda: one("SELECT coalesce(sum(amount),0) FROM finance_charge_regularizations WHERE charge_id=:c", c=F["charge"])[0]
    url = f"/api/v1/finance/controls/history-lines/{F['ledger']}/cancel"
    account = f"/api/v1/finance/reports/students/{F['student']}/account"
    boss = as_(actor_for("GESTIONNAIRE", A["id"], extra=READ))
    acc = boss.get(account)
    line = next((t for c in acc.json().get("charges", []) for t in c.get("settlements", []) if t["kind"] == "REPRISE"), None) if acc.status_code == 200 else None
    check("la fiche montre la ligne de reprise avec son identifiant (bouton « Annuler »)",
          bool(line) and line.get("ledger_id") == str(F["ledger"]) and line.get("payment_id") is None and not line["cancelled"], f"{acc.status_code} {line} {acc.text[:120]}")

    cashier = as_(actor_for("CAISSIER", A["id"], drop={SUP}))
    r = cashier.post(url, json={"reason": "erreur de reprise"}, headers=key())
    check("un caissier ne peut pas annuler une ligne de reprise", r.status_code == 403, f"{r.status_code} {r.text[:120]}")

    boss = as_(actor_for("GESTIONNAIRE", A["id"], extra=READ))
    r = boss.post(url, json={"reason": "x"}, headers=key())
    check("le motif est obligatoire", r.status_code == 422, f"{r.status_code}")
    r = boss.post(url, json={"reason": "Octobre payé par son frère, inscrit sur le mauvais enfant"}, headers=key())
    check("un responsable annule la ligne", r.status_code == 200 and r.json().get("cancelled") is True, f"{r.status_code} {r.text[:200]}")
    n = one("SELECT count(*) FROM finance_charge_regularizations WHERE charge_id=:c", c=F["charge"])[0]
    check("contre-écriture : le hors caisse retombe à 0 et rien n'est effacé", outside() == 0 and n == 2, f"{outside()} / {n} lignes")
    neg = one("SELECT amount, created_at::date FROM finance_charge_regularizations WHERE reverses_id=:g", g=F["reg"])
    check("la contre-écriture porte la date de la ligne annulée", bool(neg) and str(neg[1]) == "2026-11-13" and neg[0] == -55000, str(neg))
    r = boss.post(url, json={"reason": "encore une fois"}, headers=key())
    check("une ligne ne s'annule qu'une seule fois", r.status_code == 409, f"{r.status_code} {r.text[:120]}")

    acc = boss.get(account).json()
    ch = next(c for c in acc["charges"] if c["id"] == str(F["charge"]))
    check("la fiche garde la ligne marquée « Annulé » et octobre redevient dû",
          any(t["kind"] == "REPRISE" and t["cancelled"] for t in ch["settlements"]) and float(ch["balance"]) == 55000
          and not any(t["kind"] == "HORS_CAISSE" for t in ch["settlements"]), str(ch)[:300])
    bal = boss.get(f"/api/v1/finance/checkout/balance/{F['enr']}")
    it = [x for x in bal.json().get("items", []) if x.get("id") == str(F["charge"])] if bal.status_code == 200 else []
    check("la caisse voit octobre à payer (55 000 FC)", bool(it) and float(it[0].get("remaining") or 0) == 55000, f"{bal.status_code} {it} {bal.text[:150]}")
    audit = one("SELECT count(*) FROM audit_events WHERE school_id=:s AND action='CANCEL_FINANCE_HISTORY_LINE' AND entity_id=:e", s=A["id"], e=str(F["ledger"]))[0]
    check("l'annulation est dans le journal d'audit", audit == 1, str(audit))

    try:
        sql("INSERT INTO finance_charge_regularizations(school_id,charge_id,amount,reason,actor_user_id) VALUES(:s,:c,-1,'x',:u)", s=A["id"], c=F["charge"], u=F["uid"])
        refused = False
    except Exception:
        refused = True
    check("la base refuse un montant négatif qui n'annule aucune ligne", refused)
    sql("INSERT INTO finance_charge_regularizations(school_id,charge_id,amount,reason,actor_user_id) VALUES(:s,:c,55000,'Reprise : octobre du bon enfant',:u)",
        s=A["id"], c=F["charge"], u=F["uid"])
    check("après annulation, le mois peut de nouveau être réglé une fois", outside() == 55000, str(outside()))


def main() -> int:
    A = school("A")
    run(A)
    H.CLIENT.__exit__(None, None, None)
    fails = [r for r in H.RESULTS if r[0] == "FAIL"]
    print(f"\n{len(H.RESULTS) - len(fails)}/{len(H.RESULTS)} PASS · {len(fails)} FAIL")
    return 1 if fails else 0


if __name__ == "__main__":
    raise SystemExit(main())
