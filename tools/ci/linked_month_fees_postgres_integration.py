"""Frais liés d'un même mois — vraie caisse HTTP + vraie PostgreSQL (propriétaire, 29/11/2026, EXCELLENCIA COLLEGE RIZIKI).

En option technique, le mois vaut 83 000 = minerval 63 000 + frais de pratique 20 000. Une caissière pouvait encaisser les
63 000 et laisser les 20 000 ouverts. Désormais :
1. les deux frais du mois sont proposés ensemble au guichet (et l'action conseillée prend le mois entier) ;
2. un frais du mois seul est refusé, rien n'est encaissé ;
3. un paiement partiel est partagé au prorata (41 500 = 31 500 + 10 000), jamais un frais payé et l'autre ouvert ;
4. le mois suivant attend que le mois soit soldé ; une école avec le minerval seul ne change pas.

    python tools/local/isolated_db.py env <db> -- ../.venv/Scripts/python.exe ../tools/ci/linked_month_fees_postgres_integration.py
"""
from __future__ import annotations

import sys
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import three_roles_postgres_integration as H  # noqa: E402
from three_roles_postgres_integration import actor_for, as_, check, key, one, school, sql  # noqa: E402


def fixture(A: dict) -> dict:
    """Un élève d'option technique : minerval 63 000 + frais de pratique 20 000, en septembre et en octobre."""
    sid, y, cls = A["id"], A["year"], A["classes"]["SECONDAIRE"]
    enr = one("SELECT id FROM enrollments WHERE student_id=:s", s=A["pupils"]["SECONDAIRE"])[0]
    sql("UPDATE enrollments SET status='VALIDATED' WHERE id=:e", e=enr)
    out = {"enrollment": enr}
    fees = {}
    for code, label in (("MINERVAL", "Minerval"), ("MINERVAL_PRATIQUE", "Frais de pratique")):
        fees[code] = uuid.uuid4()
        sql("INSERT INTO fee_types(id,school_id,code,label,periodicity,default_currency,regulatory,enabled) VALUES(:i,:s,:c,:l,'MONTHLY','CDF',false,true)",
            i=fees[code], s=sid, c=code, l=label)
    for month, period, order, due in (("sep", "Septembre", 1, "2026-09-01"), ("oct", "Octobre", 2, "2026-10-01")):
        for code, amount, short in (("MINERVAL", 63000, "m"), ("MINERVAL_PRATIQUE", 20000, "p")):
            sch, ch = uuid.uuid4(), uuid.uuid4()
            label = f"{'Minerval' if code == 'MINERVAL' else 'Frais de pratique'} — {period}"
            sql("""INSERT INTO fee_schedules(id,school_id,academic_year_id,class_id,fee_type_id,period_code,period_label,period_order,due_date,amount,currency)
                   VALUES(:i,:s,:y,:c,:f,:p,:l,:o,:d,:a,'CDF')""", i=sch, s=sid, y=y, c=cls, f=fees[code], p=f"{order:02d}", l=period, o=order, d=due, a=amount)
            sql("""INSERT INTO finance_charges(id,school_id,enrollment_id,label,currency,net_amount,periodicity,period_label,period_order,due_date,sequence_group,sequence_order,fee_type_id,schedule_id)
                   VALUES(:i,:s,:e,:l,'CDF',:a,'MONTHLY',:pl,:o,:d,'MONTHLY:SCOLARITE',:o,:f,:sch)""",
                i=ch, s=sid, e=enr, l=label, a=amount, pl=period, o=order, d=due, f=fees[code], sch=sch)
            out[short + "_" + month] = str(ch)
    return out


def run(A: dict) -> None:
    print("\n== Frais liés d'un même mois : minerval + frais de pratique (29/11/2026)")
    f = fixture(A)
    as_(actor_for("CAISSIER", A["id"]))
    c = H.CLIENT
    o = c.post("/api/v1/finance/cash/open", json={"opening_cdf": "0", "opening_usd": "0"}, headers=key())
    check("caisse ouverte", o.status_code in (200, 201), o.text[:150])
    pay = lambda ids, amount: c.post("/api/v1/finance/checkout/collect", json={"enrollment_id": str(f["enrollment"]), "charge_ids": ids,
                                                                              "amount": str(amount), "currency": "CDF"}, headers=key())
    paid = lambda name: float(one("SELECT paid_amount FROM finance_charges WHERE id=:i", i=f[name])[0])
    items = {x["id"]: x for x in c.get(f"/api/v1/finance/checkout/balance/{f['enrollment']}").json().get("items", [])}
    check("1. minerval ET frais de pratique de septembre proposés ensemble ; octobre attend",
          items[f["m_sep"]]["eligible"] and items[f["p_sep"]]["eligible"] and items[f["m_sep"]]["together"] == [f["p_sep"]]
          and not items[f["m_oct"]]["eligible"] and not items[f["p_oct"]]["eligible"], str({k[:8]: (v["eligible"], v.get("together")) for k, v in items.items()}))
    rec = c.get(f"/api/v1/finance/checkout/recommended/{f['enrollment']}").json()
    check("1. l'action conseillée prend le mois entier : 83 000", {a["charge_id"] for a in rec.get("allocations", [])} == {f["m_sep"], f["p_sep"]}
          and float(rec.get("total", 0)) == 83000, str(rec)[:200])
    r = pay([f["m_sep"]], 63000)
    check("2. le minerval seul (63 000) → refusé, rien encaissé", r.status_code in (400, 409, 422) and "ensemble" in r.text and paid("m_sep") == 0,
          f"{r.status_code} {r.text[:160]}")
    r = pay([f["p_sep"]], 20000)
    check("2. les frais de pratique seuls → refusés", r.status_code in (400, 409, 422) and paid("p_sep") == 0, f"{r.status_code} {r.text[:120]}")
    r = pay([f["m_sep"], f["p_sep"]], 41500)
    check("3. 41 500 pour le mois → 31 500 au minerval et 10 000 aux frais de pratique", r.status_code in (200, 201)
          and paid("m_sep") == 31500 and paid("p_sep") == 10000, f"{r.status_code} {r.text[:160]}")
    r = pay([f["m_oct"], f["p_oct"]], 83000)
    check("4. octobre avant la fin de septembre → refusé", r.status_code in (400, 409, 422) and paid("m_oct") == 0, f"{r.status_code} {r.text[:120]}")
    r = pay([f["m_sep"], f["p_sep"], f["m_oct"], f["p_oct"]], 124500)
    check("3-4. 124 500 : septembre soldé, octobre payé en entier", r.status_code in (200, 201) and paid("m_sep") == 63000 and paid("p_sep") == 20000
          and paid("m_oct") == 63000 and paid("p_oct") == 20000, f"{r.status_code} {r.text[:160]}")
    lines = [x["label"] for x in r.json().get("allocations", [])] if r.status_code in (200, 201) else []
    check("le reçu nomme chaque frais (minerval, frais de pratique)", any("Frais de pratique" in x for x in lines) and any("Minerval" in x for x in lines), str(lines))


def main() -> int:
    A = school("A")
    run(A)
    H.CLIENT.__exit__(None, None, None)
    fails = [r for r in H.RESULTS if r[0] == "FAIL"]
    print(f"\n{len(H.RESULTS) - len(fails)}/{len(H.RESULTS)} PASS · {len(fails)} FAIL")
    return 1 if fails else 0


if __name__ == "__main__":
    raise SystemExit(main())
