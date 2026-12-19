"""« Retenues du mois » — real HTTP + real PostgreSQL (owner, 2026-12-19).

One sheet with every staff child in « retenue à la source », one confirmation for the month, all or nothing, never a cash
entry nor a receipt; the undo makes the fees owed again; another school sees nothing.

    python tools/local/isolated_db.py env <db> -- ../.venv/Scripts/python.exe ../tools/ci/payroll_month_postgres_integration.py

CI=true, localhost only (three_roles_postgres_integration). Exits 1 on any FAIL.
"""
from __future__ import annotations

import sys
import uuid
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import three_roles_postgres_integration as H  # noqa: E402
from three_roles_postgres_integration import RUN, actor_for, as_, check, key, one, school, sql  # noqa: E402

P = "/api/v1/personnel"
MONTHS = [(1, "Septembre", -90), (2, "Octobre", -60), (3, "Novembre", -30), (4, "Décembre", 30), (10, "Juin", -100)]   # June due at the enrollment


def pupil(A, name, staff=None, mode="PAYROLL"):
    sid, st, enr = A["id"], uuid.uuid4(), uuid.uuid4()
    sql("""INSERT INTO students(id,school_id,family_id,matricule,last_name,middle_name,first_name,gender)
           VALUES(:i,:s,:f,:m,:n,'RETENUE','Eleve','F')""", i=st, s=sid, f=A["families"]["PRIMAIRE"], m=f"RET-{name}-{RUN}", n=name)
    sql("INSERT INTO enrollments(id,school_id,student_id,academic_year_id,class_id,status,enrolled_on) VALUES(:i,:s,:st,:y,:c,'VALIDATED','2026-09-01')",
        i=enr, s=sid, st=st, y=A["year"], c=A["classes"]["PRIMAIRE"])
    charges = {}
    for order, label, days in MONTHS:
        charges[label] = uuid.uuid4()
        sql("""INSERT INTO finance_charges(id,school_id,enrollment_id,label,currency,net_amount,paid_amount,periodicity,period_label,period_order,due_date)
               VALUES(:i,:s,:e,:l,'CDF',50000,0,'MONTHLY',:p,:o,:d)""",
            i=charges[label], s=sid, e=enr, l=f"Minerval {label}", p=label, o=order, d=date.today() + timedelta(days=days))
    if staff:
        link = uuid.uuid4()
        sql("INSERT INTO staff_student_links(id,school_id,staff_id,student_id) VALUES(:i,:s,:a,:st)", i=link, s=sid, a=staff, st=st)
        sql("INSERT INTO staff_student_finance_preferences(school_id,staff_student_link_id,responsibility_mode) VALUES(:s,:l,:m)", s=sid, l=link, m=mode)
    return st, charges


def paid(c) -> float:
    return float(one("SELECT paid_amount FROM finance_charges WHERE id=:c", c=c)[0])


def run(A: dict, B: dict) -> None:
    print("\n== Retenues du mois (19/12/2026)")
    sid = A["id"]; staff = uuid.uuid4()
    sql("INSERT INTO staff_members(id,school_id,employee_no,last_name) VALUES(:i,:s,:n,'AGENT')", i=staff, s=sid, n=f"RAG-{RUN}")
    a, b = pupil(A, "ALPHA", staff), pupil(A, "BETA", staff)
    family, stranger = pupil(A, "FAMILLE", staff, "FAMILY"), pupil(A, "AUTRE")
    manager = actor_for("GESTIONNAIRE", sid)
    sheet = lambda q="", who=manager: as_(who).get(f"{P}/payroll-deductions/sheet{q}")  # noqa: E731
    post = lambda body, who=manager, k=None, path="month": as_(who).post(f"{P}/payroll-deductions/{path}", json=body, headers=k or key())  # noqa: E731
    line = lambda child, month, amount="50000": {"charge_id": str(child[1][month]), "amount": amount}  # noqa: E731

    r = sheet(); s = r.json()
    check("la liste propose le premier mois à retenir", r.status_code == 200 and s["month"] == 1, r.text)
    check("seuls les deux enfants en retenue sont listés, l'enfant qui paie à la caisse est compté à part",
          {i["student_id"] for i in s["items"]} == {str(a[0]), str(b[0])} and s["family_payers"] == 1, s)
    k = key(); body = {"month": 1, "items": [line(a, "Septembre"), line(b, "Septembre")]}
    r = post(body, k=k); first = r.json(); again = post(body, k=k)
    check("une seule confirmation règle le mois des deux enfants", r.status_code == 200 and first["children"] == 2 and paid(a[1]["Septembre"]) == paid(b[1]["Septembre"]) == 50000, r.text)
    check("le même envoi répété ne retient pas deux fois", again.status_code == 200 and again.json() == first
          and one("SELECT count(*) FROM finance_noncash_settlements WHERE school_id=:s", s=sid)[0] == 2, again.text)
    check("ni paiement, ni caisse", one("SELECT count(*) FROM finance_payments WHERE school_id=:s", s=sid)[0] == 0
          and one("SELECT count(*) FROM finance_cash_sessions WHERE school_id=:s", s=sid)[0] == 0)
    check("le mois suivant est proposé", sheet().json()["month"] == 2)
    r = post({"month": 2, "items": [line(a, "Octobre", "20000")]})
    s = sheet("?month=2").json(); rest = {i["student_id"]: i["balance"] for i in s["items"]}
    check("retenue partielle : le reste demeure dû", r.status_code == 200 and float(rest[str(a[0])]) == 30000 and float(rest[str(b[0])]) == 50000, rest)
    r = post({"month": 2, "items": [line(b, "Octobre"), line(a, "Octobre", "30001")]})
    check("montant trop grand : refus en français avec le nom, rien n'est enregistré", r.status_code == 409 and "ALPHA" in r.text and paid(b[1]["Octobre"]) == 0, r.text)
    for name, bad in (("frais d'un autre mois", line(a, "Novembre")), ("enfant qui n'est pas en retenue", line(family, "Octobre")), ("enfant sans agent", line(stranger, "Octobre"))):
        check(f"{name} : refusé", post({"month": 2, "items": [bad]}).status_code == 409)
    check("frais en double : refusé", post({"month": 2, "items": [line(b, "Octobre")] * 2}).status_code == 409)
    r = post({"month": 4, "items": [line(a, "Décembre")]})
    check("mois à venir : refusé", r.status_code == 409 and "pas encore commencé" in r.text, r.text)
    check("liste vide : refusée", post({"month": 2, "items": []}).status_code == 422)
    post({"month": 3, "items": [line(a, "Novembre"), line(b, "Novembre")]})
    s = sheet().json()
    check("juin, dû d'avance, n'est jamais proposé", s["month"] != 10 and next(m for m in s["months"] if m["order"] == 10)["advance"] is True, s["months"])
    r = post({"settlement_ids": first["settlement_ids"], "reason": "Erreur de mois"}, path="cancel-month")
    check("annulation : septembre redevient dû", r.status_code == 200 and paid(a[1]["Septembre"]) == paid(b[1]["Septembre"]) == 0, r.text)
    r = as_(manager).post(f"{P}/{staff}/children/{a[0]}/payroll-deductions", json={}, headers=key())
    check("fiche de l'agent : sans mois coché, rien n'est réglé", r.status_code == 422 and "Cochez" in r.text and paid(a[1]["Décembre"]) == 0, r.text)
    nope = actor_for("GESTIONNAIRE", sid, drop={"personnel.payroll_deduction.confirm"})
    check("sans le droit : 403", post({"month": 2, "items": [line(b, "Octobre")]}, who=nope).status_code == 403)
    other = actor_for("GESTIONNAIRE", B["id"])
    check("une autre école ne voit rien et ne peut rien retenir", sheet(who=other).json()["items"] == []
          and post({"month": 2, "items": [line(b, "Octobre")]}, who=other).status_code == 409 and paid(b[1]["Octobre"]) == 0)


if __name__ == "__main__":
    run(school("RETA"), school("RETB"))
    H.CLIENT.__exit__(None, None, None)
    bad = [n for s, n in H.RESULTS if s == "FAIL"]
    print(f"\n{len(H.RESULTS) - len(bad)} PASS / {len(bad)} FAIL")
    sys.exit(1 if bad else 0)
