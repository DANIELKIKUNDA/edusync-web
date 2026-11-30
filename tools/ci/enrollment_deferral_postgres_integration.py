"""Report de juin (obligation d'inscription) — vraie caisse HTTP + vraie PostgreSQL (propriétaire, 29/11/2026, Riziki).

Juin se paie à l'inscription. La famille Kasongo Kyamata ne l'a pas encore payé : aucun autre mois ne pouvait être encaissé.
1. sans report : septembre seul est refusé (juin d'abord) ;
2. la caissière ne peut pas reporter (403) ; date passée, au-delà de la fin d'année, ou un frais qui n'est pas d'inscription → refusé ;
3. la direction reporte juin (motif + date limite) : septembre s'encaisse, juin reste dû et payable à tout moment ;
4. un report expiré bloque de nouveau ; annuler le report bloque de nouveau ; tout est tracé dans l'audit.

    python tools/local/isolated_db.py env <db> -- ../.venv/Scripts/python.exe ../tools/ci/enrollment_deferral_postgres_integration.py
"""
from __future__ import annotations

import sys
import uuid
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import three_roles_postgres_integration as H  # noqa: E402
from three_roles_postgres_integration import actor_for, as_, check, key, one, school, sql  # noqa: E402


def fixture(A: dict) -> dict:
    """Minerval 60 000 : septembre, octobre, et juin exigé à l'inscription (non payé)."""
    sid, y, cls = A["id"], A["year"], A["classes"]["SECONDAIRE"]
    enr = one("SELECT id FROM enrollments WHERE student_id=:s", s=A["pupils"]["SECONDAIRE"])[0]
    sql("UPDATE enrollments SET status='VALIDATED' WHERE id=:e", e=enr)
    fee = uuid.uuid4()
    sql("INSERT INTO fee_types(id,school_id,code,label,periodicity,default_currency,regulatory,enabled) VALUES(:i,:s,'MINERVAL','Minerval','MONTHLY','CDF',false,true)",
        i=fee, s=sid)
    sql("""INSERT INTO school_billing_policy(school_id,month_due_at_enrollment) VALUES(:s,'06')
           ON CONFLICT(school_id) DO UPDATE SET month_due_at_enrollment='06'""", s=sid)
    sql("""INSERT INTO school_admission_conditions(school_id,academic_year_id,fee_type_id,label,scope_type,scope_ref,required,payment_timing)
           VALUES(:s,:y,:f,'Minerval de juin','SCHOOL','*',true,'AT_ENROLLMENT')""", s=sid, y=y, f=fee)
    out = {"enrollment": enr}
    for name, code, period, order, due in (("sep", "09", "Septembre", 1, "2026-09-01"), ("oct", "10", "Octobre", 2, "2026-10-01"),
                                           ("jun", "06", "Juin", 10, "2027-06-01")):
        sch, ch = uuid.uuid4(), uuid.uuid4()
        sql("""INSERT INTO fee_schedules(id,school_id,academic_year_id,class_id,fee_type_id,period_code,period_label,period_order,due_date,amount,currency)
               VALUES(:i,:s,:y,:c,:f,:p,:l,:o,:d,60000,'CDF')""", i=sch, s=sid, y=y, c=cls, f=fee, p=code, l=period, o=order, d=due)
        sql("""INSERT INTO finance_charges(id,school_id,enrollment_id,label,currency,net_amount,periodicity,period_label,period_order,due_date,sequence_group,sequence_order,fee_type_id,schedule_id)
               VALUES(:i,:s,:e,:l,'CDF',60000,'MONTHLY',:pl,:o,:d,'MONTHLY:SCOLARITE',:o,:f,:sch)""",
            i=ch, s=sid, e=enr, l=f"Minerval — {period}", pl=period, o=order, d=due, f=fee, sch=sch)
        out[name] = str(ch)
    return out


def run(A: dict) -> None:
    print("\n== Report de juin, obligation d'inscription (29/11/2026)")
    f = fixture(A)
    base = f"/api/v1/finance/controls/enrollments/{f['enrollment']}/deferrals"
    paid = lambda name: float(one("SELECT paid_amount FROM finance_charges WHERE id=:i", i=f[name])[0])
    caisse = actor_for("CAISSIER", A["id"])
    gestion = actor_for("GESTIONNAIRE", A["id"])
    c = as_(caisse)
    o = c.post("/api/v1/finance/cash/open", json={"opening_cdf": "0", "opening_usd": "0"}, headers=key())
    check("caisse ouverte", o.status_code in (200, 201), o.text[:150])
    pay = lambda ids, amount: as_(caisse).post("/api/v1/finance/checkout/collect", json={"enrollment_id": str(f["enrollment"]), "charge_ids": ids,
                                                                                       "amount": str(amount), "currency": "CDF"}, headers=key())
    r = pay([f["sep"]], 60000)
    check("1. sans report : septembre refusé tant que juin (inscription) n'est pas payé", r.status_code in (400, 409, 422)
          and "inscription" in r.text and paid("sep") == 0, f"{r.status_code} {r.text[:160]}")
    defer = lambda actor, charge, until, reason="La famille paiera juin en février": as_(actor).post(base, json={"charge_id": charge, "until_date": str(until), "reason": reason}, headers=key())
    soon = date.today() + timedelta(days=60)
    r = defer(caisse, f["jun"], soon)
    check("2. la caissière ne peut pas reporter (403)", r.status_code == 403, f"{r.status_code} {r.text[:120]}")
    r = defer(gestion, f["jun"], date.today() - timedelta(days=1))
    check("2. date limite passée → refusé", r.status_code == 409, f"{r.status_code} {r.text[:120]}")
    r = defer(gestion, f["jun"], date(2027, 7, 2))
    check("2. au-delà de la fin de l'année scolaire → refusé", r.status_code == 409 and "fin de l'année" in r.text, f"{r.status_code} {r.text[:160]}")
    r = defer(gestion, f["sep"], soon)
    check("2. septembre n'est pas un frais d'inscription → refusé", r.status_code == 409 and "inscription" in r.text, f"{r.status_code} {r.text[:160]}")
    lst = as_(gestion).get(base).json()
    check("2. la liste propose juin comme frais reportable", [i["charge_id"] for i in lst.get("deferrable", [])] == [f["jun"]], str(lst)[:200])
    r = defer(gestion, f["jun"], soon)
    check("3. la direction reporte juin (motif + date limite)", r.status_code == 200, f"{r.status_code} {r.text[:160]}")
    dep = r.json().get("id") if r.status_code == 200 else None
    r = defer(gestion, f["jun"], soon)
    check("3. un second report en même temps → refusé", r.status_code == 409 and "déjà reporté" in r.text, f"{r.status_code} {r.text[:120]}")
    rec = as_(caisse).get(f"/api/v1/finance/checkout/recommended/{f['enrollment']}").json()
    check("3. l'action conseillée devient septembre (plus juin)", [a["charge_id"] for a in rec.get("allocations", [])] == [f["sep"]], str(rec)[:200])
    r = pay([f["sep"]], 60000)
    check("3. septembre s'encaisse ; juin reste dû", r.status_code in (200, 201) and paid("sep") == 60000 and paid("jun") == 0, f"{r.status_code} {r.text[:160]}")
    items = {x["id"]: x for x in as_(caisse).get(f"/api/v1/finance/checkout/balance/{f['enrollment']}").json().get("items", [])}
    check("3. juin reste proposé au guichet (payable quand la famille apporte l'argent)", f["jun"] in items and items[f["jun"]]["eligible"], str(list(items))[:200])
    sql("UPDATE finance_charge_deferrals SET until_date=CURRENT_DATE-1 WHERE id=:i", i=dep)
    r = pay([f["oct"]], 60000)
    check("4. report expiré : octobre de nouveau bloqué par juin", r.status_code in (400, 409, 422) and paid("oct") == 0, f"{r.status_code} {r.text[:160]}")
    sql("UPDATE finance_charge_deferrals SET until_date=CURRENT_DATE+30 WHERE id=:i", i=dep)
    r = as_(gestion).post(f"/api/v1/finance/controls/deferrals/{dep}/end", json={"reason": "La famille a apporté l'argent"}, headers=key())
    check("4. la direction annule le report", r.status_code == 200, f"{r.status_code} {r.text[:120]}")
    r = pay([f["oct"]], 60000)
    check("4. après annulation : octobre de nouveau bloqué par juin", r.status_code in (400, 409, 422) and paid("oct") == 0, f"{r.status_code} {r.text[:120]}")
    r = pay([f["jun"], f["oct"]], 120000)
    check("4. juin + octobre ensemble → encaissés", r.status_code in (200, 201) and paid("jun") == 60000 and paid("oct") == 60000, f"{r.status_code} {r.text[:160]}")
    n = one("SELECT count(*) FROM audit_events WHERE school_id=:s AND action IN ('DEFER_ENROLLMENT_CHARGE','END_ENROLLMENT_CHARGE_DEFERRAL')", s=A["id"])
    check("4. report et annulation tracés dans l'audit", n is not None and int(n[0]) == 2, str(n))


def main() -> int:
    A = school("A")
    run(A)
    H.CLIENT.__exit__(None, None, None)
    fails = [r for r in H.RESULTS if r[0] == "FAIL"]
    print(f"\n{len(H.RESULTS) - len(fails)}/{len(H.RESULTS)} PASS · {len(fails)} FAIL")
    return 1 if fails else 0


if __name__ == "__main__":
    raise SystemExit(main())
