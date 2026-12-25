"""« Qui voit quoi dans mon école » — real PostgreSQL (owner, 2026-12-12: « chaque école a sa propre politique » ; « le
préfet ne doit pas voir l'argent mais suivre combien sont en ordre » ; « si l'école veut, le préfet voit toutes les
finances »). Each public, at each level, never receives more than the school opened.

    python tools/local/isolated_db.py env <db> -- ../.venv/Scripts/python.exe ../tools/ci/visibility_policy_postgres_integration.py
"""
from __future__ import annotations

import sys
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from three_roles_postgres_integration import CLIENT, ENGINE, RESULTS, actor_for, as_, check, school, sql  # noqa: E402
from pedagogy_referential_postgres_integration import school_class  # noqa: E402
from pedagogy_results_postgres_integration import pupil  # noqa: E402
from sqlalchemy import text  # noqa: E402

from edusync.modules.visibility.application.access import narrow
from edusync.modules.visibility.domain import policy as vp  # noqa: E402


def member(role: str, A: dict, scope=("SCHOOL", None), also: str | None = None):
    """A real member: the account, the role assignment and its scope (and a second role when asked)."""
    actor = actor_for(role, A["id"], scope=scope)
    for code in [role] + ([also] if also else []):
        aid = uuid.uuid4()
        sql("""INSERT INTO rbac_assignments(id,user_id,role_id,school_id,membership_id) SELECT :a,:u,r.id,:s,:m FROM rbac_roles r
               WHERE r.code=:c AND r.kind='SCHOOL_STANDARD'""", a=aid, u=actor.user_id, s=A["id"], m=actor.membership_id, c=code)
        sql("INSERT INTO rbac_assignment_scopes(assignment_id,scope_type,scope_value) VALUES(:a,:t,:v)", a=aid, t=scope[0], v=scope[1])
    return actor


def effective(actor, A) -> frozenset:
    with ENGINE.begin() as c:
        c.execute(text("SELECT set_config('app.school_id', :s, true)"), {"s": str(A["id"])})
        from edusync.adapters.postgres_repositories import PostgresMembershipRepository
        return narrow(c, A["id"], actor.user_id, PostgresMembershipRepository(c).permissions(actor.membership_id))


def run() -> None:
    print("\n== Qui voit quoi dans mon école — niveaux 0 à 4 appliqués par le serveur (12/12/2026)")
    A = school("A")
    admin = member("ADMIN_SYSTEME_ECOLE", A)
    prefet = member("PREFET_ETUDES", A, scope=("SECTION", "SECONDAIRE"))
    prefet_caissier = member("PREFET_ETUDES", A, scope=("SECTION", "SECONDAIRE"), also="CAISSIER")
    titular, teacher = member("ENSEIGNANT", A), member("ENSEIGNANT", A)
    h1, h2 = school_class(A, "SECONDAIRE", "1re CG V", "H1", "CG"), school_class(A, "SECONDAIRE", "2e CG V", "H2", "CG")
    sql("INSERT INTO pedagogy_class_titulars(class_id,school_id,membership_id) VALUES(:c,:s,:m)", c=h1, s=A["id"], m=titular.membership_id)
    kids = {n: pupil(A, h1, n, g) for n, g in (("AMANI", "F"), ("BORA", "M"), ("CIKU", "F"))}
    for name, paid in (("AMANI", 30000), ("BORA", 10000), ("CIKU", 0)):
        enr = sql("SELECT id FROM enrollments WHERE student_id=:s", s=kids[name]).scalar_one()
        for month, order in (("Septembre", 1), ("Octobre", 2)):
            sql("""INSERT INTO finance_charges(id,school_id,enrollment_id,label,currency,net_amount,paid_amount,due_date,periodicity,period_label,period_order)
                   VALUES(:i,:s,:e,:l,'CDF',15000,:p,'2026-10-30','MONTHLY',:m,:o)""", i=uuid.uuid4(), s=A["id"], e=enr, l=f"Minerval — {month}",
                p=min(paid, 15000), m=month, o=order)
            paid = max(paid - 15000, 0)

    mine = as_(titular).get("/api/v1/classes/mine").json()["items"]
    check("« Ma classe » du titulaire : 3 élèves, 2 filles, 1 garçon (sans argent)", len(mine) == 1 and mine[0]["active"] == 3
          and mine[0]["active_f"] == 2 and mine[0]["active_m"] == 1 and "remaining" not in mine[0], mine)
    check("« Ma classe » : un enseignant non titulaire n'a pas de classe", as_(teacher).get("/api/v1/classes/mine").json()["items"] == [])
    money = lambda a: {c for c in effective(a, A) if vp.is_money(c)}
    check("sans choix de l'école : rien ne change, le préfet garde sa finance", "finance.dashboard.read" in money(prefet))
    check("sans choix de l'école : le titulaire ne voit pas les paiements", as_(titular).get(f"/api/v1/finance/standing?class_id={h1}").status_code == 403)
    check("seule la personne qui gère les accès règle « qui voit quoi »",
          as_(prefet).put("/api/v1/settings/visibility-policy", json={"template": "TRANSPARENT"}).status_code == 403)
    check("un niveau impossible est refusé (titulaire en finance complète)",
          as_(admin).put("/api/v1/settings/visibility-policy", json={"levels": {"TITULAIRE": 4}}).status_code == 422)

    r = as_(admin).put("/api/v1/settings/visibility-policy", json={"template": "COLLABORATIF"})
    check("modèle « Collaboratif » choisi", r.status_code == 200 and {a["code"]: a["level"] for a in r.json()["audiences"]}["DIRECTION_SECTION"] == 2, r.text[:200])
    check("préfet au niveau 2 : il ne reçoit plus aucun droit sur l'argent", not money(prefet), sorted(money(prefet))[:5])
    check("préfet qui est aussi caissier : il garde les droits du caissier", "finance.checkout.collect" in money(prefet_caissier) or
          any(c.startswith("finance.checkout") for c in money(prefet_caissier)), sorted(money(prefet_caissier))[:6])
    s = as_(prefet).get(f"/api/v1/finance/standing?class_id={h1}").json()
    rows = {x["student_name"].split()[0]: x for x in s["data"]["rows"]}
    check("préfet niveau 2 : qui est en ordre et les mois de retard, jamais de montant",
          s["level"] == 2 and rows["AMANI"]["in_order"] and rows["CIKU"]["late"] == 2 and "remaining" not in rows["CIKU"]
          and "remaining" not in s["data"], s)
    s = as_(titular).get(f"/api/v1/finance/standing?class_id={h1}").json()
    rows = {x["student_name"].split()[0]: x for x in s["data"]["rows"]}
    check("titulaire niveau 1 : 1 élève sur 3 en ordre, sans mois ni montant",
          s["data"]["counts"] == {"students": 3, "in_order": 1, "not_in_order": 2} and set(rows["BORA"]) == {"student_id", "student_name", "in_order"}, s)
    check("titulaire : pas la situation d'une autre classe", as_(titular).get(f"/api/v1/finance/standing?class_id={h2}").status_code == 403)
    check("enseignant non titulaire : aucune classe à suivre", as_(teacher).get("/api/v1/finance/standing/classes").json()["items"] == [])
    cls = {c["label"]: c["level"] for c in as_(prefet).get("/api/v1/finance/standing/classes").json()["items"]}
    check("préfet : les classes de sa section, au niveau ouvert", cls.get("1re CG V") == 2 and cls.get("2e CG V") == 2, cls)

    as_(admin).put("/api/v1/settings/visibility-policy", json={"levels": {"TITULAIRE": 3, "DIRECTION_SECTION": 4}})
    s = as_(titular).get(f"/api/v1/finance/standing?class_id={h1}").json()
    rows = {x["student_name"].split()[0]: x for x in s["data"]["rows"]}
    check("titulaire niveau 3 : le reste à payer de chaque élève", float(rows["CIKU"]["remaining"]) == 30000 and rows["BORA"]["partial"], rows.get("CIKU"))
    check("« si l'école veut, le préfet voit toutes les finances » : niveau 4, sa finance revient", "finance.dashboard.read" in money(prefet))
    n = sql("SELECT count(*) FROM audit_events WHERE school_id=:s AND action='SCHOOL_VISIBILITY_POLICY_CHANGED'", s=A["id"]).scalar_one()
    check("chaque changement est tracé (qui, quand, avant, après)", n == 2, n)


def main() -> int:
    run()
    CLIENT.__exit__(None, None, None)
    fails = [r for r in RESULTS if r[0] == "FAIL"]
    print(f"\n{len(RESULTS) - len(fails)}/{len(RESULTS)} PASS · {len(fails)} FAIL")
    return 1 if fails else 0


if __name__ == "__main__":
    raise SystemExit(main())
