"""V2 lot 0 — modules of a school — real HTTP + real PostgreSQL (owner, 2026-11-22).

« Chaque école n'aura pas la V2 : on va la vendre séparément » ; « il faut permettre aux écoles existantes qui n'ont pas
de module de leur donner des modules ». Checks:
1. an existing school receives the eight V1 modules by migration 0123 — and running it again adds nothing;
2. a school created by the platform starts with the eight V1 modules, never with the pedagogy;
3. a school WITHOUT the pedagogy: /pedagogy/overview refused (403 MODULE_NOT_ACTIVE) for every role, /access/me lists
   its modules without ACADEMIC, and the V1 work goes on (no gating);
4. the platform: reading needs the right; activating needs the right AND a recent code (step-up); motif required;
5. activation → the school reaches the V2 route; withdrawal → refused again; history kept (REVOKED), audit written;
6. the socle can neither be withdrawn nor re-activated; a suspended school cannot receive a module; replay = same answer;
7. assigning a subscription to a school whose modules are already in service no longer fails (the module is kept).

    python tools/local/isolated_db.py env <db> -- ../.venv/Scripts/python.exe ../tools/ci/school_modules_postgres_integration.py

8. (2026-12-23) Finance is a switch too: « Pédagogie seule », « Finance seule », both; withdrawal cuts every money right,
   deletes nothing, and comes back; a school in service without row keeps its finance.

CI=true, localhost only (three_roles_postgres_integration). Exits 1 on any FAIL.
"""
from __future__ import annotations

import sys
import uuid
from dataclasses import replace
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import three_roles_postgres_integration as H  # noqa: E402
from three_roles_postgres_integration import APP, CLIENT, RESULTS, ROOT, actor_for, as_, check, one, school, sql  # noqa: E402
from edusync.bootstrap.dependencies import require_platform_actor  # noqa: E402
from edusync.adapters.postgres_alert_supervision import evaluate_school  # noqa: E402
from edusync.modules.school_modules.domain.catalog import is_finance_right  # noqa: E402
from edusync.adapters.postgres_visibility import narrow  # noqa: E402
from edusync.shared.application.context import ActorContext  # noqa: E402
from sqlalchemy import text  # noqa: E402

V1 = {"CORE_SCHOOL", "ENROLLMENT", "FINANCE", "RECOVERY", "REPORTS", "PERSONNEL", "DOCUMENTS", "COMMUNICATIONS"}
PLATFORM: dict[str, ActorContext] = {}
APP.dependency_overrides[require_platform_actor] = lambda: PLATFORM["actor"]
MIGRATION = (ROOT / "backend/migrations/0123_school_modules.sql").read_text(encoding="utf-8")


def platform(caps: set[str], *, stepped_up: bool) -> ActorContext:
    uid, sid = uuid.uuid4(), uuid.uuid4()
    sql("INSERT INTO users(id,email,full_name,password_hash,active,version) VALUES(:i,:e,'Plateforme','x',true,1)", i=uid, e=f"pf-{uid.hex[:8]}@example.test")
    sql("""INSERT INTO user_device_sessions(id,user_id,token_hash,user_version,mfa_stepup_at)
           VALUES(:i,:u,:h,1,CASE WHEN :up THEN now() END)""", i=sid, u=uid, h=uuid.uuid4().hex + uuid.uuid4().hex, up=stepped_up)
    return ActorContext(user_id=uid, school_id=None, membership_id=None, permissions=frozenset(caps), session_id=sid)


def as_platform(actor: ActorContext):
    PLATFORM["actor"] = actor
    return CLIENT


def active(school_id) -> set[str]:
    return {r[0] for r in sql("SELECT module_code FROM saas_entitlements WHERE school_id=:s AND status='ACTIVE'", s=school_id)}


def change(actor, school_id, code, kind, reason="Contrat pédagogie signé (test CI)", key=None):
    return as_platform(actor).post(f"/api/v1/platform/schools/{school_id}/modules/{code}/{kind}", json={"reason": reason},
                                   headers={"Idempotency-Key": key or f"mod-{uuid.uuid4().hex}"})


def run() -> None:
    print("\n== V2 lot 0 — modules des écoles (22/11/2026)")
    A, B = school("A"), school("B")
    check("avant la migration, l'école de test n'a aucun module", active(A["id"]) == set(), active(A["id"]))
    with H.ENGINE.begin() as c:                                   # replay the migration: A and B are « existing » schools
        c.exec_driver_sql(MIGRATION)
    check("migration 0123 : école existante → les 8 modules V1", active(A["id"]) == V1 and active(B["id"]) == V1, active(A["id"]))
    with H.ENGINE.begin() as c:
        c.exec_driver_sql(MIGRATION)
    n = one("SELECT count(*) FROM saas_entitlements WHERE school_id=:s", s=A["id"])[0]
    check("migration rejouée : aucun doublon", n == 8, n)
    check("aucune école ne reçoit la Pédagogie par la migration", "ACADEMIC" not in active(A["id"]))
    src = one("SELECT count(*) FROM saas_entitlements WHERE school_id=:s AND source='MIGRATION' AND subscription_id IS NULL", s=A["id"])[0]
    check("modules V1 marqués « déjà en service » (source MIGRATION, sans abonnement)", src == 8, src)

    manager = platform({"platform.schools.create", "platform.schools.read", "platform.school_modules.read", "platform.school_modules.manage"}, stepped_up=True)
    r = as_platform(manager).post("/api/v1/platform/schools", json={"name": f"École Nouvelle {H.RUN}", "province": "Kinshasa"},
                                  headers={"Idempotency-Key": f"new-{uuid.uuid4().hex}"})
    new_id = r.json().get("id") if r.status_code == 201 else None
    check("nouvelle école créée par la plateforme", r.status_code == 201, r.text[:200])
    check("nouvelle école → les 8 modules V1 dès la création, sans la Pédagogie", new_id and active(new_id) == V1, new_id and active(new_id))

    roles = {code: actor_for(code, A["id"]) for code in ("ADMIN_SYSTEME_ECOLE", "PROMOTEUR", "PREFET_ETUDES", "GESTIONNAIRE")}
    refused = {code: as_(a).get("/api/v1/pedagogy/overview") for code, a in roles.items()}
    check("école SANS Pédagogie : route V2 refusée pour tous les rôles (403 MODULE_NOT_ACTIVE)",
          all(x.status_code == 403 and "MODULE_NOT_ACTIVE" in x.text for x in refused.values()),
          {k: x.status_code for k, x in refused.items()})
    me = as_(roles["ADMIN_SYSTEME_ECOLE"]).get("/api/v1/access/me").json()
    check("/access/me : modules de l'école listés, sans la Pédagogie", set(me.get("modules", [])) == V1, me.get("modules"))
    check("école sans Pédagogie : le travail V1 continue (aucun blocage)",
          as_(roles["GESTIONNAIRE"]).get("/api/v1/schooling/families").status_code == 200)

    reader = platform({"platform.schools.read"}, stepped_up=True)
    check("lire les modules d'une école exige le droit", as_platform(reader).get(f"/api/v1/platform/schools/{A['id']}/modules").status_code == 403)
    collab = platform({"platform.schools.read", "platform.school_modules.read"}, stepped_up=True)
    view = as_platform(collab).get(f"/api/v1/platform/schools/{A['id']}/modules")
    body = view.json() if view.status_code == 200 else {}
    acad = next((m for m in body.get("modules", []) if m["code"] == "ACADEMIC"), {})
    check("fiche modules : V1 actifs, Pédagogie inactive, consultation seule pour le collaborateur",
          view.status_code == 200 and {m["code"] for m in body["modules"] if m["active"]} == V1 and acad.get("active") is False
          and body.get("can_manage") is False, view.text[:200])
    check("le collaborateur ne peut pas activer", change(collab, A["id"], "ACADEMIC", "activate").status_code == 403)
    no_code = platform({"platform.school_modules.manage"}, stepped_up=False)
    r = change(no_code, A["id"], "ACADEMIC", "activate")
    check("activer exige un code de confirmation récent (step-up)", r.status_code == 403 and "MFA_STEP_UP_REQUIRED" in r.text, r.text[:160])
    r = as_platform(manager).post(f"/api/v1/platform/schools/{A['id']}/modules/ACADEMIC/activate", json={"reason": "ok"},
                                  headers={"Idempotency-Key": f"mod-{uuid.uuid4().hex}"})
    check("motif obligatoire", r.status_code == 422, r.status_code)
    check("sans Idempotency-Key : refus", as_platform(manager).post(f"/api/v1/platform/schools/{A['id']}/modules/ACADEMIC/activate",
          json={"reason": "Contrat signé (test)"}).status_code == 400)

    k = f"mod-{uuid.uuid4().hex}"
    r = change(manager, A["id"], "ACADEMIC", "activate", key=k)
    check("activation de la Pédagogie pour l'école A", r.status_code == 200 and r.json().get("active") is True, r.text[:200])
    again = change(manager, A["id"], "ACADEMIC", "activate", key=k)
    check("même demande rejouée : même réponse, rien de plus",
          again.status_code == 200 and again.headers.get("Idempotent-Replayed") == "true"
          and one("SELECT count(*) FROM saas_entitlements WHERE school_id=:s AND module_code='ACADEMIC'", s=A["id"])[0] == 1, again.text[:120])
    check("activer deux fois : refus clair", change(manager, A["id"], "ACADEMIC", "activate").status_code == 409)
    ok = as_(roles["PREFET_ETUDES"]).get("/api/v1/pedagogy/overview")
    check("école A AVEC Pédagogie : la route V2 répond", ok.status_code == 200 and ok.json().get("active") is True, ok.text[:160])
    check("école B (sans Pédagogie) reste refusée", as_(actor_for("ADMIN_SYSTEME_ECOLE", B["id"])).get("/api/v1/pedagogy/overview").status_code == 403)
    check("/access/me de l'école A : ACADEMIC apparaît", "ACADEMIC" in as_(roles["ADMIN_SYSTEME_ECOLE"]).get("/api/v1/access/me").json().get("modules", []))
    audit = one("SELECT count(*) FROM audit_events WHERE school_id=:s AND action='SCHOOL_MODULE_ACTIVATED' AND reason LIKE 'Contrat%'", s=A["id"])[0]
    check("activation inscrite au journal d'audit, avec son motif", audit == 1, audit)

    r = change(manager, A["id"], "ACADEMIC", "withdraw", reason="Fin du contrat pédagogie (test CI)")
    check("retrait de la Pédagogie", r.status_code == 200 and r.json().get("active") is False, r.text[:200])
    check("après retrait : la route V2 est de nouveau refusée", as_(roles["PREFET_ETUDES"]).get("/api/v1/pedagogy/overview").status_code == 403)
    hist = one("SELECT status, ends_at IS NOT NULL FROM saas_entitlements WHERE school_id=:s AND module_code='ACADEMIC'", s=A["id"])
    check("historique conservé (ligne REVOKED datée, jamais supprimée)", hist and hist[0] == "REVOKED" and hist[1], hist)
    check("réactivation possible après un retrait", change(manager, A["id"], "ACADEMIC", "activate").status_code == 200)
    check("retrait journalisé", one("SELECT count(*) FROM audit_events WHERE school_id=:s AND action='SCHOOL_MODULE_WITHDRAWN'", s=A["id"])[0] == 1)

    r = change(manager, A["id"], "DOCUMENTS", "withdraw")
    check("un module du socle ne se retire pas", r.status_code == 409 and "V1" in r.text, r.text[:160])
    check("un module du socle ne s'active pas à part", change(manager, A["id"], "DOCUMENTS", "activate").status_code == 409)
    check("module inconnu : 404", change(manager, A["id"], "INCONNU", "activate").status_code == 404)
    check("école inconnue : 404", change(manager, uuid.uuid4(), "ACADEMIC", "activate").status_code == 404)
    sql("UPDATE schools SET status='SUSPENDED' WHERE id=:s", s=B["id"])
    r = change(manager, B["id"], "ACADEMIC", "activate")
    check("école suspendue : aucun module activé", r.status_code == 409 and "suspendue" in r.text, r.text[:160])
    sql("UPDATE schools SET status='ACTIVE' WHERE id=:s", s=B["id"])

    plan, ver = uuid.uuid4(), uuid.uuid4()           # a published plan that contains FINANCE, already in service at B
    sql("INSERT INTO saas_plans(id,code,name,status) VALUES(:i,:c,'Finances','ACTIVE')", i=plan, c=f"FIN-{H.RUN}-{plan.hex[:6]}")
    sql("""INSERT INTO saas_plan_versions(id,plan_id,version,billing_cycle,currency,amount,grace_days,effective_from,status)
           VALUES(:i,:p,1,'MONTHLY','USD',60,10,:f,'PUBLISHED')""", i=ver, p=plan, f=date.today())
    sql("INSERT INTO saas_plan_modules(plan_version_id,module_code) VALUES(:v,'FINANCE'),(:v,'CORE_SCHOOL')", v=ver)
    billing = platform({"platform.billing.read", "platform.billing.subscriptions.manage"}, stepped_up=True)
    r = as_platform(billing).post("/api/v1/platform/billing/subscriptions", headers={"Idempotency-Key": f"sub-{uuid.uuid4().hex}"},
                                  json={"school_id": str(B["id"]), "plan_version_id": str(ver), "starts_on": date.today().isoformat(),
                                        "initial_status": "PENDING_PAYMENT", "reason": "Essai lot 0 (CI)"})
    check("abonnement attribué à une école dont les modules sont déjà en service : plus d'échec", r.status_code in (200, 201), r.text[:200])
    n = one("SELECT count(*) FROM saas_entitlements WHERE school_id=:s AND module_code='FINANCE' AND status='ACTIVE'", s=B["id"])[0]
    check("le module déjà en service est conservé, sans doublon", n == 1, n)


ROLES = ("ADMIN_SYSTEME_ECOLE", "PROMOTEUR", "GESTIONNAIRE", "CAISSIER", "PREFET_ETUDES", "SECRETARIAT", "ENSEIGNANT")


def real(role: str, school_id):
    """The member as the server sees it at each request: role rights, then the central cut (narrow)."""
    a = actor_for(role, school_id)
    with H.ENGINE.begin() as c:
        c.execute(text("SELECT set_config('app.school_id', :s, true)"), {"s": str(school_id)})
        rights, scopes = narrow(c, school_id, a.user_id, a.permissions, a.capability_scopes)
    return replace(a, permissions=frozenset(rights), capability_scopes=tuple(scopes))


def secretary(school_id, *, also: str | None = None, active_role=None, revoke=False):
    """A real secretariat (assignment in base), as the server computes it."""
    a = actor_for("SECRETARIAT", school_id)
    ids = {}
    for code in ["SECRETARIAT"] + ([also] if also else []):
        aid = uuid.uuid4()
        ids[code] = sql("SELECT id FROM rbac_roles WHERE code=:c AND school_id IS NULL", c=code).scalar_one()
        sql("INSERT INTO rbac_assignments(id,user_id,role_id,school_id,membership_id) VALUES(:a,:u,:r,:s,:m)", a=aid, u=a.user_id, r=ids[code], s=school_id, m=a.membership_id)
        sql("INSERT INTO rbac_assignment_scopes(assignment_id,scope_type,scope_value) VALUES(:a,'SCHOOL',NULL)", a=aid)
    with H.ENGINE.begin() as c:
        c.execute(text("SELECT set_config('app.school_id', :s, true)"), {"s": str(school_id)})
        rights, scopes = narrow(c, school_id, a.user_id, a.permissions, a.capability_scopes, str(ids[active_role]) if active_role else None)
    return replace(a, permissions=frozenset(rights), capability_scopes=tuple(scopes))


def money_rights(school_id) -> dict[str, int]:
    return {r: sum(1 for c in real(r, school_id).permissions if is_finance_right(c)) for r in ROLES}


def fill(school_id) -> dict:
    """One open class with a fee due at the enrollment."""
    y, sec, cls, fee = (uuid.uuid4() for _ in range(4))
    sql("INSERT INTO academic_years(id,school_id,code,label,start_date,end_date,status) VALUES(:i,:s,'2026-2027','2026-2027','2026-09-01','2027-07-01','ACTIVE')", i=y, s=school_id)
    sql("INSERT INTO school_sections(id,school_id,code,label) VALUES(:i,:s,'PRIMAIRE','Primaire')", i=sec, s=school_id)
    sql("INSERT INTO school_classes(id,school_id,academic_year_id,section_id,code,label) VALUES(:i,:s,:y,:c,'P1A','1re A')", i=cls, s=school_id, y=y, c=sec)
    sql("INSERT INTO fee_types(id,school_id,code,label,periodicity,default_currency,regulatory,enabled) VALUES(:i,:s,'INSCRIPTION','Inscription','ONE_TIME','CDF',false,true)", i=fee, s=school_id)
    sql("""INSERT INTO fee_schedules(id,school_id,academic_year_id,class_id,fee_type_id,period_code,period_label,period_order,due_date,amount,currency)
           VALUES(:i,:s,:y,:c,:f,'*','Inscription',NULL,'2026-09-01',15000,'CDF')""", i=uuid.uuid4(), s=school_id, y=y, c=cls, f=fee)
    return {"year": y, "class": cls}


def enroll(school_id, cls, name: str, *, preview=False, who=None):
    body = {"household_confidence": "NONE", "primary_guardian": {"full_name": f"Parent {name}"},
            "children": [{"last_name": name, "middle_name": "TEST", "first_name": "Eleve", "class_id": str(cls), "gender": "F"}]}
    url = "/api/v1/schooling/enrollments/family" + ("/preview" if preview else "")
    return as_(who or real("CAISSIER", school_id)).post(url, json=body, headers={"Idempotency-Key": f"enr-{uuid.uuid4().hex}"})


def charges(school_id) -> int:
    return one("SELECT count(*) FROM finance_charges WHERE school_id=:s", s=school_id)[0]


MONEY_ROUTES = ("/api/v1/finance/recovery/monthly", "/api/v1/finance/checkout/search?q=ELEVE", "/api/v1/settings/fee-types", "/api/v1/settings/tariffs")


def finance_switch() -> None:
    print("\n== Modules à la carte — Finance / Pédagogie / les deux (23/12/2026)")
    manager = platform({"platform.schools.create", "platform.schools.read", "platform.school_modules.read", "platform.school_modules.manage"}, stepped_up=True)

    def create(name, actor=manager, **choice):
        return as_platform(actor).post("/api/v1/platform/schools", json={"name": f"{name} {H.RUN}", "province": "Kinshasa", **choice},
                                       headers={"Idempotency-Key": f"new-{uuid.uuid4().hex}"})

    old = school("OLD")                                               # a school in service, never touched by the console, no row at all
    before = {r: sum(1 for c in actor_for(r, old["id"]).permissions if is_finance_right(c)) for r in ROLES}
    check("école déjà en service, sans aucune ligne de module : chaque rôle garde tous ses droits d'argent", money_rights(old["id"]) == before and before["CAISSIER"] > 5,
          (before, money_rights(old["id"])))
    sql("""INSERT INTO saas_entitlements(school_id,module_code,source,status,starts_at,ends_at,reason)
           VALUES(:s,'FINANCE','MANUAL','SUSPENDED',now()-interval '9 days',now()-interval '1 day','essai')""", s=old["id"])
    check("droit suspendu ou date dépassée : la finance ne se ferme jamais toute seule", money_rights(old["id"]) == before)

    check("ni Finance ni Pédagogie : refus", create("École Vide", finance=False).status_code == 422)
    simple = platform({"platform.schools.create"}, stepped_up=True)
    check("choisir les modules exige le droit de les gérer", create("École Sans Droit", simple, finance=False, pedagogy=True).status_code == 403)
    check("sans ce droit, une école normale se crée toujours", create("École Normale", simple).status_code == 201)

    ped = create("École Pédagogie", finance=False, pedagogy=True); fin = create("École Finance", finance=True, pedagogy=False)
    both = create("École Complète", finance=True, pedagogy=True)
    check("trois écoles créées avec leur choix", [x.status_code for x in (ped, fin, both)] == [201] * 3, ped.text[:200])
    ped, fin, both = (uuid.UUID(x.json()["id"]) for x in (ped, fin, both))
    check("modules enregistrés selon le choix", "ACADEMIC" in active(ped) and not active(ped) & {"FINANCE", "RECOVERY", "REPORTS"} and active(fin) == V1
          and active(both) == V1 | {"ACADEMIC"}, (active(ped), active(fin), active(both)))

    # the sales formulas (owner, 2026-12-28): the parents' portal is chosen at the creation, on top of the other two
    fp, pp, full = create("École Fin Parents", parents=True), create("École Péd Parents", finance=False, pedagogy=True, parents=True), create("École Système", pedagogy=True, parents=True)
    check("portail parents choisi à la création : trois écoles créées", [x.status_code for x in (fp, pp, full)] == [201] * 3, fp.text[:200])
    names = [as_platform(manager).get(f"/api/v1/platform/schools/{i}/modules").json().get("formula") for i in
             (fin, ped, both, *(x.json().get("id") for x in (fp, pp, full)))]
    check("la fiche dit la formule de chaque école", names == ["Finance", "Pédagogie", "Finance + Pédagogie", "Finance + Portail parents",
          "Pédagogie + Portail parents", "Système complet"], names)
    check("portail parents : actif seulement là où il est choisi", "PARENT_PORTAL" in active(uuid.UUID(fp.json()["id"])) and not any("PARENT_PORTAL" in active(i) for i in (fin, ped, both)))
    check("portail parents seul : refus", create("École Parents", finance=False, parents=True).status_code == 422)
    check("portail parents sans le droit des modules : refus", create("École Sans Droit P", simple, parents=True).status_code == 403)

    check("Pédagogie seule : aucun rôle ne garde un seul droit d'argent", set(money_rights(ped).values()) == {0}, money_rights(ped))
    codes = {(r, u): as_(real(r, ped)).get(u).status_code for r in ("PROMOTEUR", "GESTIONNAIRE", "CAISSIER") for u in MONEY_ROUTES}
    check("Pédagogie seule : le serveur refuse les routes d'argent, même au promoteur et au caissier", set(codes.values()) == {403}, codes)
    me = as_(real("PROMOTEUR", ped)).get("/api/v1/access/me").json()
    check("Pédagogie seule : aucun menu ni bouton d'argent, et l'écran le sait", me["finance_module"] is False
          and not {n["key"] for n in me["navigation"]} & {"finance"} and not [w for w in me["widgets"] if w["module"] == "finance"]
          and not [a for a in me["actions"] if a["module"] == "finance"], [n["key"] for n in me["navigation"]])
    check("Pédagogie seule : la pédagogie marche", as_(real("PREFET_ETUDES", ped)).get("/api/v1/pedagogy/overview").status_code == 200)
    P = fill(ped)
    r = enroll(ped, P["class"], "AMANI", preview=True)
    check("Pédagogie seule : la vérification de l'inscription ne demande rien à payer", r.status_code == 200 and not r.json()["conditions"]["requires_payment"]
          and not r.json()["conditions"]["blocked"], r.text[:250])
    r = enroll(ped, P["class"], "AMANI")
    check("Pédagogie seule : l'élève est inscrit sans aucun frais", r.status_code == 201 and charges(ped) == 0, (r.text[:200], charges(ped)))
    sec = secretary(ped)
    r = enroll(ped, P["class"], "DALIA", who=sec)
    check("Pédagogie seule : le Secrétariat inscrit un élève, sans frais", r.status_code == 201 and charges(ped) == 0, r.text[:200])
    check("Pédagogie seule : le Secrétariat ne reçoit aucun droit d'argent", not [c for c in sec.permissions if is_finance_right(c)])
    check("Pédagogie seule : le Secrétariat trouve le foyer (première étape)", "families.resolve" in sec.permissions)
    check("Secrétariat qui travaille comme enseignant : pas d'inscription", "enrollments.create" not in secretary(ped, also="ENSEIGNANT", active_role="ENSEIGNANT").permissions)
    check("un autre rôle ne gagne rien (enseignant)", "enrollments.create" not in real("ENSEIGNANT", ped).permissions)
    r = enroll(fin, fill(fin)["class"], "ELIE", who=secretary(fin))
    check("école avec Finance : le Secrétariat n'inscrit toujours pas", r.status_code == 403, r.text[:160])
    admin = real("ADMIN_SYSTEME_ECOLE", ped)
    step = lambda: {i["code"]: i["state"] for i in as_(admin).get("/api/v1/settings/overview").json()["readiness"]["items"]}  # noqa: E731
    items = set(step())
    check("Pédagogie sans préfet ni directeur : l'accueil demande de créer leurs comptes", step().get("PEDAGOGY_LEADER") == "TO_COMPLETE", step())
    prefet, aid = actor_for("PREFET_ETUDES", ped), uuid.uuid4()
    sql("""INSERT INTO rbac_assignments(id,user_id,role_id,school_id,membership_id)
           SELECT :a,:u,id,:s,:m FROM rbac_roles WHERE code='PREFET_ETUDES' AND school_id IS NULL""", a=aid, u=prefet.user_id, s=ped, m=prefet.membership_id)
    sql("INSERT INTO rbac_assignment_scopes(assignment_id,scope_type,scope_value) VALUES(:a,'SECTION','SECONDAIRE')", a=aid)
    check("le préfet a son compte : l'étape est faite, sans rien lui donner de plus", step().get("PEDAGOGY_LEADER") == "READY", step())
    check("une école sans Pédagogie n'en entend pas parler", "PEDAGOGY_LEADER" not in {i["code"] for i in as_(real("ADMIN_SYSTEME_ECOLE", fin)).get("/api/v1/settings/overview").json()["readiness"]["items"]})
    check("Pédagogie seule : la mise en service ne réclame ni frais ni tarifs", items and not items & {"FEE_TYPES", "TARIFFS"}, items)
    with H.ENGINE.begin() as c:
        c.execute(text("SELECT set_config('app.school_id', :s, true)"), {"s": str(ped)})
        evaluate_school(c, ped)
    n = one("SELECT count(*) FROM supervision_incidents WHERE school_id=:s AND (domain IN ('FINANCE','CASH') OR rule_code='ENROLLMENTS_WITHOUT_CHARGES')", s=ped)[0]
    check("Pédagogie seule : la Vigie ne parle pas d'argent", n == 0, n)

    check("Finance seule : droits d'argent complets", money_rights(fin) == before, money_rights(fin))
    r = as_(real("PREFET_ETUDES", fin)).get("/api/v1/pedagogy/overview")
    check("Finance seule : la pédagogie est refusée", r.status_code == 403 and "MODULE_NOT_ACTIVE" in r.text, r.text[:120])
    F = {"class": one("SELECT id FROM school_classes WHERE school_id=:s", s=fin)[0]}
    r = enroll(fin, F["class"], "BORA", preview=True)
    check("Finance seule : les frais d'inscription sont bien demandés", r.status_code == 200 and charges(fin) == 0 and as_(real("PROMOTEUR", fin)).get(
          "/api/v1/access/me").json()["finance_module"] is True, r.text[:200])
    r = change(manager, fin, "FINANCE", "withdraw")
    check("retirer le seul module d'une école : refus clair", r.status_code == 409 and "seul module" in r.text, r.text[:160])

    B = fill(both)
    st, en = uuid.uuid4(), uuid.uuid4()
    fam = uuid.uuid4()
    sql("INSERT INTO families(id,school_id,code,display_name) VALUES(:i,:s,'F-1','Famille CIKU')", i=fam, s=both)
    sql("INSERT INTO students(id,school_id,family_id,matricule,last_name,middle_name,first_name,gender) VALUES(:i,:s,:f,:m,'CIKU','TEST','Eleve','F')", i=st, s=both, f=fam, m=f"M-{en.hex[:8]}")
    sql("INSERT INTO enrollments(id,school_id,student_id,academic_year_id,class_id) VALUES(:i,:s,:st,:y,:c)", i=en, s=both, st=st, y=B["year"], c=B["class"])
    sql("""INSERT INTO finance_charges(id,school_id,enrollment_id,label,currency,net_amount,paid_amount,due_date,periodicity)
           VALUES(:i,:s,:e,'Inscription','CDF',15000,5000,'2026-09-01','ONE_OFF')""", i=uuid.uuid4(), s=both, e=en)
    snap = lambda: one("SELECT count(*), sum(net_amount), sum(paid_amount) FROM finance_charges WHERE school_id=:s", s=both)  # noqa: E731
    was = tuple(snap())
    no_code = platform({"platform.school_modules.manage"}, stepped_up=False)
    check("retirer la Finance exige le code de confirmation", change(no_code, both, "FINANCE", "withdraw").status_code == 403)
    r = change(manager, both, "FINANCE", "withdraw", reason="Fin du contrat finance (test CI)")
    check("école avec les deux : la Finance se retire, avec recouvrement et rapports", r.status_code == 200 and not active(both) & {"FINANCE", "RECOVERY", "REPORTS"}, r.text[:200])
    check("retrait : plus aucun droit d'argent, tout de suite", set(money_rights(both).values()) == {0}, money_rights(both))
    check("retrait : rien n'est effacé (frais et sommes payées intacts)", tuple(snap()) == was, (was, tuple(snap())))
    check("retrait journalisé avec son motif", one("SELECT count(*) FROM audit_events WHERE school_id=:s AND action='SCHOOL_MODULE_WITHDRAWN' AND reason LIKE 'Fin du contrat%'", s=both)[0] == 1)
    r = change(manager, both, "FINANCE", "activate", reason="Nouveau contrat finance (test CI)")
    check("réactivation : la Finance et ses droits reviennent, les frais aussi", r.status_code == 200 and {"FINANCE", "RECOVERY", "REPORTS"} <= active(both)
          and money_rights(both) == before and tuple(snap()) == was, r.text[:200])
    r = change(manager, ped, "FINANCE", "activate", reason="L'école prend la finance (test CI)")
    check("Pédagogie seule qui prend la Finance plus tard : tout s'ouvre", r.status_code == 200 and money_rights(ped) == before, r.text[:200])


def main() -> int:
    run()
    finance_switch()
    CLIENT.__exit__(None, None, None)
    fails = [r for r in RESULTS if r[0] == "FAIL"]
    print(f"\n{len(RESULTS) - len(fails)}/{len(RESULTS)} PASS · {len(fails)} FAIL")
    return 1 if fails else 0


if __name__ == "__main__":
    raise SystemExit(main())
