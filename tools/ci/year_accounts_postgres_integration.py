"""Les comptes de tous les élèves de l'année = la fiche « Compte de l'élève » — vraie API + vraie PostgreSQL (31/12/2026).

L'appareil garde les mois de chaque élève pour répondre sans internet (« combien de mois Kasongo a payé ? »). Ce test prouve
que la copie de l'année dit exactement ce que dit la fiche d'un élève (même texte SQL), et que le périmètre s'applique :
une direction de section ne voit que sa section.

    CI=true python ../tools/ci/year_accounts_postgres_integration.py
"""
from __future__ import annotations

import sys
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import three_roles_postgres_integration as H  # noqa: E402
from three_roles_postgres_integration import actor_for, as_, check, school, sql  # noqa: E402


def run(A: dict) -> None:
    print("\n== Les comptes de l'année = la fiche de chaque élève (31/12/2026)")
    for sec in ("PRIMAIRE", "SECONDAIRE"):
        enrollment = H.one("SELECT id FROM enrollments WHERE student_id=:s", s=A["pupils"][sec])[0]
        for order, (label, net, paid) in enumerate((("Septembre", 50000, 50000), ("Octobre", 50000, 20000), ("Novembre", 50000, 0)), start=1):
            sql("""INSERT INTO finance_charges(id,school_id,enrollment_id,label,currency,net_amount,paid_amount,period_label,period_order,due_date,status)
                   VALUES(:i,:s,:e,:l,'CDF',:n,:p,:l,:o,:d,'ACTIVE')""", i=uuid.uuid4(), s=A["id"], e=enrollment, l=label, n=net, p=paid, o=order,
                d=f"2026-{8 + order:02d}-28")
    manager = actor_for("GESTIONNAIRE", A["id"])
    r = as_(manager).get(f"/api/v1/finance/reports/students/accounts?year_id={A['year']}")
    check("la copie de l'année répond", r.status_code == 200, f"{r.status_code} {r.text[:200]}")
    items = {i["student_id"]: i for i in (r.json()["items"] if r.status_code == 200 else [])}
    for sec in ("PRIMAIRE", "SECONDAIRE"):
        one_pupil = as_(manager).get(f"/api/v1/finance/reports/students/{A['pupils'][sec]}/account").json()["charges"]
        copy = items.get(str(A["pupils"][sec]), {}).get("charges")
        diff = [(k, a.get(k), b.get(k)) for a, b in zip(copy or [], one_pupil) for k in set(a) | set(b) if a.get(k) != b.get(k)][:4]
        check(f"{sec.lower()} : la copie dit exactement ce que dit la fiche", copy == one_pupil, f"{len(copy or [])}/{len(one_pupil)} {diff}")
    reste = [c["balance"] for c in items.get(str(A["pupils"]["PRIMAIRE"]), {}).get("charges", [])]
    check("les soldes : septembre payé, octobre en partie, novembre à payer", reste == ["0.00", "30000.00", "50000.00"], str(reste))

    section = actor_for("DIRECTION_SECTION", A["id"], scope=("SECTION", "PRIMAIRE"), extra={"students.account.read"})
    seen = {i["student_id"] for i in as_(section).get(f"/api/v1/finance/reports/students/accounts?year_id={A['year']}").json().get("items", [])}
    check("une direction de section ne voit que sa section", str(A["pupils"]["PRIMAIRE"]) in seen and str(A["pupils"]["SECONDAIRE"]) not in seen, str(seen))
    nobody = actor_for("CAISSIER", A["id"], drop={"students.account.read"})
    check("sans le droit du compte de l'élève : refusé", as_(nobody).get(f"/api/v1/finance/reports/students/accounts?year_id={A['year']}").status_code == 403)


def main() -> int:
    A = school("A")
    run(A)
    H.CLIENT.__exit__(None, None, None)
    fails = [r for r in H.RESULTS if r[0] == "FAIL"]
    print(f"\n{len(H.RESULTS) - len(fails)}/{len(H.RESULTS)} PASS · {len(fails)} FAIL")
    return 1 if fails else 0


if __name__ == "__main__":
    raise SystemExit(main())
