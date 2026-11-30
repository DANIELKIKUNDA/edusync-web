"""Avantage pour un élève DÉJÀ inscrit — vraie API HTTP + vraie PostgreSQL (propriétaire, 29/11/2026, reprise Riziki).

Les élèves importés ne pouvaient jamais devenir « Famille nombreuse » ni « Enfant d'agent » : l'avantage ne se choisissait
qu'à l'inscription. Désormais, la direction (droit « finance.decisions.create ») peut l'attribuer ensuite :
1. la caissière ne peut pas (403) ; sans politique active → refusé ;
2. le foyer doit atteindre le seuil ; enfant d'agent sans rattachement → refusé ;
3. accordé : les échéances PAS ENCORE PAYÉES reçoivent la remise, une échéance payée n'est jamais réécrite ;
4. pas de cumul, pas deux fois ; limite par tranche ;
5. retirer : avantage désactivé (jamais supprimé), échéances non payées au plein tarif ; trace dans l'audit.

    python tools/local/isolated_db.py env <db> -- ../.venv/Scripts/python.exe ../tools/ci/benefits_after_enrollment_postgres_integration.py
"""
from __future__ import annotations

import sys
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import three_roles_postgres_integration as H  # noqa: E402
from three_roles_postgres_integration import actor_for, as_, check, key, one, school, sql  # noqa: E402


def fixture(A: dict) -> dict:
    """Une famille de 2 enfants inscrits (seuil 2) ; minerval septembre (payé) + octobre + novembre (non payés)."""
    sid, y, cls, fam = A["id"], A["year"], A["classes"]["SECONDAIRE"], A["families"]["SECONDAIRE"]
    pupil = A["pupils"]["SECONDAIRE"]
    enr = one("SELECT id FROM enrollments WHERE student_id=:s", s=pupil)[0]
    sql("UPDATE enrollments SET status='VALIDATED' WHERE id=:e", e=enr)
    sib = uuid.uuid4()
    sql("""INSERT INTO students(id,school_id,family_id,matricule,last_name,middle_name,first_name,gender)
           VALUES(:i,:s,:f,:m,'ELEVE','TEST','Frere','M')""", i=sib, s=sid, f=fam, m=f"M-SIB-{uuid.uuid4().hex[:6]}")
    sql("INSERT INTO enrollments(id,school_id,student_id,academic_year_id,class_id,status) VALUES(:i,:s,:st,:y,:c,'VALIDATED')",
        i=uuid.uuid4(), s=sid, st=sib, y=y, c=cls)
    fee = uuid.uuid4()
    sql("INSERT INTO fee_types(id,school_id,code,label,periodicity,default_currency,regulatory,enabled) VALUES(:i,:s,'MINERVAL','Minerval','MONTHLY','CDF',false,true)",
        i=fee, s=sid)
    out = {"enrollment": enr, "pupil": pupil, "sibling": sib, "fee": fee}
    for name, period, order, due, paid in (("sep", "Septembre", 1, "2026-09-01", 60000), ("oct", "Octobre", 2, "2026-10-01", 0),
                                            ("nov", "Novembre", 3, "2026-11-01", 0)):
        ch = uuid.uuid4()
        sql("""INSERT INTO finance_charges(id,school_id,enrollment_id,label,currency,net_amount,gross_amount,paid_amount,periodicity,period_label,period_order,due_date,sequence_group,sequence_order,fee_type_id)
               VALUES(:i,:s,:e,:l,'CDF',60000,60000,:p,'MONTHLY',:pl,:o,:d,'MONTHLY:SCOLARITE',:o,:f)""",
            i=ch, s=sid, e=enr, l=f"Minerval — {period}", p=paid, pl=period, o=order, d=due, f=fee)
        out[name] = ch
    return out


def policy(A: dict, kind: str, **v) -> None:
    sql("""INSERT INTO school_benefit_policies(school_id,academic_year_id,benefit_type,enabled,min_children,max_beneficiaries,discount_percent,free_beneficiaries,applies_to_fee_code)
           VALUES(:s,:y,:k,true,:mn,:mx,:pc,:fr,'SCOLARITE')
           ON CONFLICT(school_id,academic_year_id,benefit_type) DO UPDATE SET enabled=true,min_children=EXCLUDED.min_children,
             max_beneficiaries=EXCLUDED.max_beneficiaries,discount_percent=EXCLUDED.discount_percent,free_beneficiaries=EXCLUDED.free_beneficiaries""",
        s=A["id"], y=A["year"], k=kind, mn=v.get("min_children", 0), mx=v.get("max_beneficiaries", 0), pc=v.get("discount_percent", 0),
        fr=v.get("free_beneficiaries", 0))


def run(A: dict) -> None:
    print("\n== Avantage pour un élève déjà inscrit (29/11/2026)")
    f = fixture(A)
    net = lambda name: float(one("SELECT net_amount FROM finance_charges WHERE id=:i", i=f[name])[0])
    grant = lambda c, st, kind, reason="Reprise : famille de 5 enfants": c.post(f"/api/v1/schooling/students/{st}/benefits",
                                                                                json={"kind": kind, "reason": reason}, headers=key())
    caisse = as_(actor_for("CAISSIER", A["id"]))
    r = grant(caisse, f["pupil"], "LARGE_FAMILY")
    check("1. la caissière ne peut pas attribuer un avantage (403)", r.status_code == 403, f"{r.status_code} {r.text[:120]}")
    c = as_(actor_for("GESTIONNAIRE", A["id"]))
    r = grant(c, f["pupil"], "LARGE_FAMILY")
    check("1. sans politique « Famille nombreuse » active → refusé", r.status_code == 409 and "pas activée" in r.text, f"{r.status_code} {r.text[:160]}")
    policy(A, "LARGE_FAMILY", min_children=3, discount_percent=50)
    r = grant(c, f["pupil"], "LARGE_FAMILY")
    check("2. foyer de 2 enfants, seuil 3 → refusé, rien changé", r.status_code == 409 and "seuil" in r.text and net("oct") == 60000, f"{r.status_code} {r.text[:160]}")
    policy(A, "STAFF_CHILD", discount_percent=100)
    r = grant(c, f["pupil"], "STAFF_CHILD")
    check("2. enfant d'agent sans rattachement à un agent → refusé", r.status_code == 409 and "rattachez" in r.text, f"{r.status_code} {r.text[:160]}")
    policy(A, "LARGE_FAMILY", min_children=2, free_beneficiaries=1)
    sql("UPDATE school_benefit_policies SET discount_percent=0 WHERE school_id=:s AND benefit_type='LARGE_FAMILY'", s=A["id"])
    r = grant(c, f["pupil"], "LARGE_FAMILY")
    body = r.json() if r.status_code in (200, 201) else {}
    check("3. accordé : octobre et novembre gratuits, septembre (déjà payé) inchangé", r.status_code in (200, 201) and net("oct") == 0 and net("nov") == 0
          and net("sep") == 60000 and body.get("updated") == 2 and body.get("paid_kept") == 1, f"{r.status_code} {r.text[-200:]}")
    b = one("SELECT active,configured_percent,source_reference FROM student_benefits WHERE student_id=:s AND kind='LARGE_FAMILY'", s=f["pupil"])
    check("3. l'avantage est enregistré (actif, 100 %, rattaché à la famille)", b is not None and b[0] and float(b[1]) == 100
          and b[2] == str(A["families"]["SECONDAIRE"]), str(b))
    r = grant(c, f["pupil"], "LARGE_FAMILY")
    check("4. le même avantage deux fois → refusé", r.status_code == 409 and "déjà" in r.text, f"{r.status_code} {r.text[:120]}")
    r = grant(c, f["pupil"], "STAFF_CHILD")
    check("4. pas de cumul de deux avantages", r.status_code == 409 and "cumuler" in r.text, f"{r.status_code} {r.text[:120]}")
    sql("UPDATE school_benefit_policies SET per_group=true WHERE school_id=:s AND benefit_type='LARGE_FAMILY'", s=A["id"])
    r = grant(c, f["sibling"], "LARGE_FAMILY")
    check("4. par tranche : 2 enfants = 1 bénéficiaire, le frère est refusé", r.status_code == 409 and "peut avoir 1" in r.text, f"{r.status_code} {r.text[:160]}")
    r = c.post(f"/api/v1/schooling/students/{f['pupil']}/benefits/LARGE_FAMILY/end", json={"reason": "Erreur de saisie"}, headers=key())
    b = one("SELECT active FROM student_benefits WHERE student_id=:s AND kind='LARGE_FAMILY'", s=f["pupil"])
    check("5. retiré : avantage désactivé (pas supprimé), octobre et novembre au plein tarif", r.status_code == 200 and b is not None and not b[0]
          and net("oct") == 60000 and net("nov") == 60000 and net("sep") == 60000, f"{r.status_code} {r.text[:160]}")
    n = one("SELECT count(*) FROM audit_events WHERE school_id=:s AND action IN ('STUDENT_BENEFIT_GRANTED','STUDENT_BENEFIT_ENDED')", s=A["id"])
    check("5. attribution et retrait tracés dans l'audit", n is not None and int(n[0]) == 2, str(n))
    r = grant(c, f["pupil"], "LARGE_FAMILY", "Accordé de nouveau")
    check("5. réattribuable après retrait", r.status_code in (200, 201) and net("oct") == 0, f"{r.status_code} {r.text[:120]}")


def main() -> int:
    A = school("A")
    run(A)
    H.CLIENT.__exit__(None, None, None)
    fails = [r for r in H.RESULTS if r[0] == "FAIL"]
    print(f"\n{len(H.RESULTS) - len(fails)}/{len(H.RESULTS)} PASS · {len(fails)} FAIL")
    return 1 if fails else 0


if __name__ == "__main__":
    raise SystemExit(main())
