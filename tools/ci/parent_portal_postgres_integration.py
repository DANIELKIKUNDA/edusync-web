"""Portail parents, étape 1 : le compte du parent — real HTTP + real PostgreSQL (owner, 2026-12-25).

    python tools/local/isolated_db.py env <db> -- ../.venv/Scripts/python.exe ../tools/ci/parent_portal_postgres_integration.py

The parent's own sign-in is the real one (tokens, cookie, sessions); only the staff actors are replaced, as in the other scripts.
"""
from __future__ import annotations

import base64
import json
import os
import random
import sys
import uuid
from datetime import date, timedelta
from pathlib import Path

from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent))
import direction_report_postgres_integration as D  # noqa: E402
import three_roles_postgres_integration as H  # noqa: E402
from three_roles_postgres_integration import APP, actor_for, as_, check, one, school, sql  # noqa: E402

BASE, ME = "/api/v1/parents", "/api/v1/parent"
PASSWORD, OTHER = "essai-" + uuid.uuid4().hex[:8], "autre-" + uuid.uuid4().hex[:8]


def number() -> str:
    return "08" + "".join(random.choice("0123456789") for _ in range(8))


def module(school_id, code="PARENT_PORTAL"):
    sql("INSERT INTO saas_entitlements(school_id,module_code,source,status,reason) VALUES(:s,:m,'MANUAL','ACTIVE','essai') ON CONFLICT DO NOTHING", s=school_id, m=code)


def parent(A: dict, student, name: str, phone: str | None) -> str:
    g = uuid.uuid4()
    sql("INSERT INTO guardians(id,school_id,full_name,phone,normalized_phone) VALUES(:i,:s,:n,:p,:p)", i=g, s=A["id"], n=name, p=phone)
    fam = one("SELECT family_id FROM students WHERE id=:i", i=student)[0]
    sql("INSERT INTO family_guardians(school_id,family_id,guardian_id,role,is_primary) VALUES(:s,:f,:g,'MERE',true)", s=A["id"], f=fam, g=g)
    return str(g)


def phone_client() -> TestClient:
    """One telephone: its own cookies."""
    return TestClient(APP, raise_server_exceptions=False)


def enter(c: TestClient, phone: str, code: str, password: str = PASSWORD, **more):
    return c.post(ME + "/activate", json={"phone": phone, "code": code, "password": password, **more})


def bearer(r) -> dict:
    return {"Authorization": "Bearer " + r.json()["access_token"]}


def names(c: TestClient, head: dict) -> list[str]:
    r = c.get(ME + "/home", headers=head)
    return [x["full_name"].split()[0] for x in r.json()["children"]] if r.status_code == 200 else [str(r.status_code)]


def run(A: dict, B: dict) -> None:
    print("\n== Portail parents : le compte (25/12/2026)")
    sec, pri = A["classes"]["SECONDAIRE"], A["classes"]["PRIMAIRE"]
    sql("UPDATE academic_years SET status='ACTIVE' WHERE id IN (:a,:b)", a=A["year"], b=B["year"])
    admin, desk = actor_for("ADMIN_SYSTEME_ECOLE", A["id"]), actor_for("SECRETARIAT", A["id"])
    mine, mine2, other, none = (D.pupil(A, s, n)[0] for s, n in (("SECONDAIRE", "MIEN"), ("PRIMAIRE", "PETIT"), ("SECONDAIRE", "VOISIN"), ("SECONDAIRE", "SANSTEL")))
    sql("UPDATE students SET family_id=(SELECT family_id FROM students WHERE id=:a) WHERE id=:b", a=mine, b=mine2)
    tel, tel2 = number(), number()
    g1, g2 = parent(A, mine, "Maman MIEN", tel), parent(A, other, "Papa VOISIN", tel2)
    parent(A, none, "Oncle SANSTEL", None)

    r = as_(admin).get(BASE + "/classes")
    check("sans le module : refusé même à l’administrateur", r.status_code == 403 and r.json()["detail"]["code"] == "MODULE_NOT_ACTIVE", r.text)
    module(A["id"])
    check("un caissier ne donne pas d’accès", as_(actor_for("CAISSIER", A["id"])).get(BASE + "/classes").status_code == 403)
    check("un enseignant non plus", as_(actor_for("ENSEIGNANT", A["id"])).post(f"{BASE}/classes/{sec}/codes", json={"student_ids": [str(mine)]}).status_code == 403)
    lead = actor_for("DIRECTION_SECTION", A["id"], scope=("SECTION", "PRIMAIRE"))
    check("un directeur de section : sa section seulement", [c["section_code"] for c in as_(lead).get(BASE + "/classes").json()["items"]] == ["PRIMAIRE"]
          and as_(lead).get(f"{BASE}/classes/{sec}").status_code == 403 and as_(lead).post(f"{BASE}/classes/{sec}/codes", json={"student_ids": [str(mine)]}).status_code == 403)
    states = {p["name"].split()[0]: p["state"] for p in as_(desk).get(f"{BASE}/classes/{sec}").json()["items"]}
    check("la classe dit qui peut recevoir un code", states.get("MIEN") == "NONE" and states.get("SANSTEL") == "NO_PHONE", states)

    r = as_(desk).post(f"{BASE}/classes/{sec}/codes", json={"student_ids": [str(mine), str(other), str(none)]})
    out = r.json()
    papers = {p["guardian"]: p for p in out["papers"]}
    check("un papier par parent, avec tous ses enfants", r.status_code == 200 and len(papers["Maman MIEN"]["children"]) == 2 and len(out["without_phone"]) == 1, r.text[:300])
    check("les papiers sont un PDF", base64.b64decode(out["pdf"]).startswith(b"%PDF"))
    code, code2 = papers["Maman MIEN"]["code"], papers["Papa VOISIN"]["code"]
    kept = " ".join(str(x) for x in one("SELECT to_jsonb(c) FROM parent_codes c WHERE guardian_id=:g", g=g1))
    trail = " ".join(str(x[0]) for x in sql("SELECT new_json FROM audit_events WHERE school_id=:s AND action='PARENT_CODE_ISSUED'", s=A["id"]))
    check("le code n’est écrit nulle part", code.replace(" ", "") not in kept + trail and code not in kept + trail and trail != "")

    phone, thief = phone_client(), phone_client()
    check("mauvais code refusé, compté", enter(thief, tel, "00000000").status_code == 401 and one("SELECT failures FROM parent_codes WHERE guardian_id=:g", g=g1)[0] == 1)
    check("le code d’un autre parent ne va pas avec mon numéro", enter(thief, tel, code2).status_code == 401)
    check("mot de passe trop facile refusé, le code reste bon", enter(phone, tel, code, "12345678").status_code == 422)
    r = enter(phone, "+243 " + tel[1:], code)
    check("première entrée : numéro + code + mot de passe", r.status_code == 200, r.text)
    me = bearer(r)
    check("il voit ses deux enfants, pas le voisin", sorted(names(phone, me)) == ["MIEN", "PETIT"], names(phone, me))
    check("le même code ne sert pas deux fois", enter(thief, tel, code, OTHER).status_code == 401)

    H.APP.dependency_overrides.pop(H.require_school_actor)                # real guards: a parent's token on the staff routes
    try:
        doors = [phone.get(p, headers=me).status_code for p in ("/api/v1/access/me", BASE + "/classes", "/api/v1/finance/fees/students", "/api/v1/platform/schools",
                                                                 f"/api/v1/pedagogy/attendance/class/{sec}")]
        check("aucune porte du personnel ne s’ouvre à un parent", all(d in (401, 403, 404) for d in doors) and doors[:2] == [403, 403], doors)
        check("la session du parent n’ouvre pas l’espace du personnel", phone.post("/api/v1/auth/refresh").status_code == 401)
    finally:
        H.APP.dependency_overrides[H.require_school_actor] = lambda: H.CURRENT["actor"]
    check("sans jeton : refusé", phone_client().get(ME + "/home").status_code == 401)
    check("il reste connecté sur ce téléphone", names(phone, bearer(phone.post(ME + "/refresh"))) == names(phone, me))
    check("mauvais mot de passe : même réponse qu’un numéro inconnu",
          (a := phone_client().post(ME + "/login", json={"phone": tel, "password": OTHER})).status_code == 401
          and a.json() == phone_client().post(ME + "/login", json={"phone": number(), "password": OTHER}).json())

    module(B["id"])
    b_child = D.pupil(B, "SECONDAIRE", "AILLEURS")[0]
    parent(B, b_child, "Maman MIEN", tel)
    boss = actor_for("ADMIN_SYSTEME_ECOLE", B["id"])
    b_code = lambda: as_(boss).post(f"{BASE}/classes/{B['classes']['SECONDAIRE']}/codes", json={"student_ids": [str(b_child)]}).json()["papers"][0]["code"]
    c = b_code()
    r = enter(phone_client(), tel, c, OTHER)
    check("deuxième école : son mot de passe est demandé, rien ne s’ouvre", r.status_code == 409 and r.json()["detail"]["code"] == "ACCOUNT_EXISTS", r.text)
    r = enter(phone, tel, c, PASSWORD)
    check("deuxième école ajoutée au même compte", r.status_code == 200 and sorted(names(phone, bearer(r))) == ["AILLEURS", "MIEN", "PETIT"], r.text)
    old = bearer(r)
    lost = phone_client()
    r = enter(lost, tel, b_code(), OTHER, forget_old=True)
    check("mot de passe oublié avec le papier d’une école : l’autre école se ferme", r.status_code == 200 and names(lost, bearer(r)) == ["AILLEURS"], r.text)
    check("les anciens téléphones sont déconnectés", names(phone, old) == ["401"] and phone.post(ME + "/refresh").status_code == 401)

    p2 = phone_client()
    r = enter(p2, tel2, code2)
    his = bearer(r)
    check("l’autre parent voit son enfant seulement", names(p2, his) == ["VOISIN"], r.text)
    check("l’école voit qui est entré", {p["name"].split()[0]: p["state"] for p in as_(desk).get(f"{BASE}/classes/{sec}").json()["items"]}["VOISIN"] == "ACTIVE")
    sql("UPDATE saas_entitlements SET status='SUSPENDED' WHERE school_id=:s AND module_code='PARENT_PORTAL'", s=A["id"])
    check("module retiré : plus rien", names(p2, his) == [], names(p2, his))
    sql("UPDATE saas_entitlements SET status='ACTIVE' WHERE school_id=:s AND module_code='PARENT_PORTAL'", s=A["id"])
    check("l’école d’à côté ne peut pas retirer cet accès", as_(boss).post(f"{BASE}/classes/{sec}/guardians/{g2}/withdraw").status_code == 404 and names(p2, his) == ["VOISIN"])
    check("accès retiré par l’école : fermé tout de suite", as_(desk).post(f"{BASE}/classes/{sec}/guardians/{g2}/withdraw").status_code == 204 and names(p2, his) == [])

    choice = {"payments": True, "bulletins": True, "attendance": False, "conduct": True, "bulletin_rule": "PAID_MONTHS"}
    check("le secrétariat ne règle pas ce que voient les parents", as_(desk).put(BASE + "/settings", json=choice).status_code == 403)
    check("l’administrateur règle", as_(admin).put(BASE + "/settings", json=choice).status_code == 204
          and {k: v for k, v in as_(admin).get(BASE + "/settings").json().items() if k in choice} == choice)
    check("règle inconnue refusée", as_(admin).put(BASE + "/settings", json={**choice, "bulletin_rule": "X"}).status_code == 422)
    r = phone.post(ME + "/logout")
    check("se déconnecter", r.status_code == 204)
    grants = {tuple(x) for x in sql("SELECT table_name,privilege_type FROM information_schema.role_table_grants WHERE grantee='edusync_tenant' AND table_name IN ('parent_accounts','parent_sessions')")}
    check("une école ne lit jamais les comptes ni les sessions des parents", grants == set(), grants)


def file(A: dict) -> None:
    """What the parent reads, with the module of each part."""
    print("\n== Portail parents : paiements, résultats, présences, conduite")
    sec, today = A["classes"]["SECONDAIRE"], date.today()
    sql("UPDATE academic_years SET status='ACTIVE',start_date=:a,end_date=:b WHERE id=:y", a=today - timedelta(days=120), b=today + timedelta(days=120), y=A["year"])
    module(A["id"]); module(A["id"], "ACADEMIC")
    child, enrollment = D.pupil(A, "SECONDAIRE", "LECTEUR")
    other = D.pupil(A, "SECONDAIRE", "DISCRET")[0]
    tel = number()
    parent(A, child, "Papa LECTEUR", tel)
    admin = actor_for("ADMIN_SYSTEME_ECOLE", A["id"])
    code = as_(admin).post(f"{BASE}/classes/{sec}/codes", json={"student_ids": [str(child)]}).json()["papers"][0]["code"]
    phone = phone_client()
    head = bearer(enter(phone, tel, code))
    get = lambda part, who=child: phone.get(f"{ME}/children/{who}/{part}", headers=head)
    choose = lambda **k: as_(admin).put(BASE + "/settings", json={"payments": True, "bulletins": True, "attendance": True, "conduct": True, "bulletin_rule": "FREE", **k})

    fee = uuid.uuid4()
    sql("INSERT INTO fee_types(id,school_id,code,label,periodicity,default_currency,regulatory,enabled) VALUES(:i,:s,'SCOLP','Minerval','MONTHLY','CDF',false,true)", i=fee, s=A["id"])
    past, now = (today.replace(day=1) - timedelta(days=1)), today
    charges = {}
    for label, due, paid, order in (("Mois passé", past, 5000, 1), ("Mois en cours", now, 0, 2)):
        sch, charges[label] = uuid.uuid4(), uuid.uuid4()
        sql("""INSERT INTO fee_schedules(id,school_id,academic_year_id,class_id,fee_type_id,period_code,period_label,period_order,due_date,amount,currency)
               VALUES(:i,:s,:y,:c,:f,:p,:l,:o,:d,20000,'CDF')""", i=sch, s=A["id"], y=A["year"], c=sec, f=fee, p=f"{due.month:02d}", l=label, o=order, d=due)
        sql("""INSERT INTO finance_charges(id,school_id,enrollment_id,label,currency,net_amount,paid_amount,periodicity,period_label,period_order,due_date,fee_type_id,schedule_id)
               VALUES(:i,:s,:e,:l,'CDF',20000,:p,'MONTHLY',:l,:o,:d,:f,:sch)""", i=charges[label], s=A["id"], e=enrollment, l=label, p=paid, o=order, d=due, f=fee, sch=sch)
    r = get("payments")
    d = r.json()
    check("paiements : le mois passé est en retard, le mois en cours non", r.status_code == 200 and d["late_labels"] == ["Mois passé"] and d["late"][0]["amount"].startswith("15000"), r.text[:500])
    check("l’enfant d’une autre famille n’existe pas pour lui", [get(p, other).status_code for p in ("news", "payments", "results", "presence", "conduct")] == [404] * 5)
    check("un numéro d’élève inventé non plus", get("payments", uuid.uuid4()).status_code == 404)

    sql("INSERT INTO pedagogy_class_links(class_id,school_id,ref_class_code) SELECT :c,:s,code FROM ref_classes WHERE structure='SEMESTRIEL' ORDER BY code LIMIT 1", c=sec, s=A["id"])
    ref = one("SELECT ref_class_code FROM pedagogy_class_links WHERE class_id=:c", c=sec)[0]
    prog, courses = uuid.uuid4(), [x[0] for x in sql("SELECT code FROM ref_courses ORDER BY code LIMIT 2")]
    sql("INSERT INTO pedagogy_programmes(id,school_id,academic_year_id,ref_class_code,structure,status,validated_at) VALUES(:i,:s,:y,:r,'SEMESTRIEL','VALIDATED',now())", i=prog, s=A["id"], y=A["year"], r=ref)
    for n, course in enumerate(courses):
        sql("""INSERT INTO pedagogy_programme_lines(programme_id,school_id,course_code,sort_order,source,mandatory,semester_structure,calculable,has_exam,max_p1,max_p2,max_ex1,max_p3,max_p4,max_ex2,max_p5,max_p6,max_ex3)
               VALUES(:p,:s,:k,:n,'OFFICIEL',true,true,true,true,10,10,20,10,10,20,0,0,0)""", p=prog, s=A["id"], k=course, n=n + 1)
        for period, value in (("P1", 3 + 5 * n), ("P2", 1)):
            sql("""INSERT INTO pedagogy_grades(school_id,academic_year_id,class_id,student_id,course_code,period_code,status,value,max_value,entered_by)
                   VALUES(:s,:y,:c,:p,:k,:per,'NOTE',:v,10,:m)""", s=A["id"], y=A["year"], c=sec, p=child, k=course, per=period, v=value, m=admin.membership_id)
    check("des cotes saisies mais pas proclamées : le parent ne voit rien", get("results").json() == {"kept_back": None, "columns": []}, get("results").text[:300])
    snap = {"results": [{"student_id": str(child), "status": "CLASSE", "total": 11, "maximum": 20, "percent": "55.0", "place": 2, "missing": [], "success": True},
                        {"student_id": str(other), "status": "CLASSE", "total": 12, "maximum": 20, "percent": "60.0", "place": 1, "missing": [], "success": True, "name": "DISCRET"}]}
    sql("INSERT INTO pedagogy_proclamations(school_id,academic_year_id,class_id,column_code,snapshot,classified,non_classified) VALUES(:s,:y,:c,'P1',CAST(:j AS jsonb),2,0)",
        s=A["id"], y=A["year"], c=sec, j=json.dumps(snap))
    r = get("results")
    c = (r.json().get("columns") or [{}])[0]
    check("proclamé : place, pourcentage, échec et conseils", c.get("place") == 2 and c.get("percent") == "55,0" and len(c.get("failures", [])) == 1 and len(c.get("advice", [])) == 3, r.text[:600])
    check("la 2e période, pas proclamée, reste cachée ; aucun autre élève", len(r.json()["columns"]) == 1 and "DISCRET" not in r.text and str(other) not in r.text)
    choose(bulletin_rule="PAID_MONTHS")
    r = get("results").json()
    check("école qui l’exige : résultats retenus, le parent sait pourquoi", r["columns"] == [] and r["kept_back"]["labels"] == ["Mois passé"], r)
    sql("UPDATE finance_charges SET paid_amount=20000 WHERE id=:i", i=charges["Mois passé"])
    check("mois passé payé : les résultats s’ouvrent seuls", len(get("results").json()["columns"]) == 1)

    cal = uuid.uuid4()
    sql("INSERT INTO pedagogy_calendars(id,school_id,academic_year_id,structure,status,validated_at) VALUES(:i,:s,:y,'SEMESTRIEL','VALIDATED',now())", i=cal, s=A["id"], y=A["year"])
    for n, (code, a, b) in enumerate((("P1", -60, 10), ("P2", 11, 40), ("EX1", 41, 50), ("P3", 51, 80), ("P4", 81, 100), ("EX2", 101, 119)), 1):
        sql("INSERT INTO pedagogy_calendar_periods(calendar_id,school_id,code,sort_order,starts_on,ends_on) VALUES(:c,:s,:k,:n,:a,:b)",
            c=cal, s=A["id"], k=code, n=n, a=today + timedelta(days=a), b=today + timedelta(days=b))
    for back, status in ((3, "LATE"), (2, "ABSENT"), (1, "PRESENT")):
        roll = uuid.uuid4()
        sql("INSERT INTO attendance_rolls(id,school_id,academic_year_id,class_id,day,moment,taken_by,taken_at) VALUES(:i,:s,:y,:c,:d,'ENTRY',:u,now())",
            i=roll, s=A["id"], y=A["year"], c=sec, d=today - timedelta(days=back), u=admin.user_id)
        sql("INSERT INTO attendance_marks(roll_id,school_id,student_id,status) VALUES(:r,:s,:p,:t),(:r,:s,:o,'ABSENT')", r=roll, s=A["id"], p=child, o=other, t=status)
    d = get("presence").json()
    check("présences : ses jours seulement", (d["days_called"], d["absent"], d["late"], d["unjustified"]) == (3, 1, 1, 1), d)
    sql("""INSERT INTO pedagogy_conduct_facts(school_id,academic_year_id,class_id,student_id,period_code,rule_code,rule_label,points,note,occurred_on)
           VALUES(:s,:y,:c,:p,'P1','TENUE','Tenue non conforme',-2,'note du personnel',:d)""", s=A["id"], y=A["year"], c=sec, p=child, d=today)
    r = get("conduct")
    check("conduite : les points et pourquoi, sans la note du personnel", r.status_code == 200 and r.json()["periods"][0]["points"] in (96, 98) and "note du personnel" not in r.text, r.text[:500])
    check("accueil : l’essentiel", {"ABSENT", "RESULTS"} <= {n["kind"] for n in get("news").json()["items"]}, get("news").text[:300])
    choose(payments=False, attendance=False)
    check("partie fermée par l’école : refusée par le serveur", [get(p).status_code for p in ("payments", "presence", "results", "conduct")] == [403, 403, 200, 200])
    sql("UPDATE family_guardians SET active=false WHERE guardian_id IN (SELECT guardian_id FROM parent_links WHERE school_id=:s) AND family_id=(SELECT family_id FROM students WHERE id=:p)", s=A["id"], p=child)
    check("il n’est plus responsable de la famille : fermé tout de suite", get("results").status_code == 404)


if __name__ == "__main__":
    part = os.environ.get("PARENT_PART", "")          # "account" or "file" to run one half; nothing = both (CI)
    if part != "file":
        run(school("PA"), school("PB"))
    if part != "account":
        file(school("PC"))
    bad = [n for s, n in H.RESULTS if s == "FAIL"]
    print(f"\n{len(H.RESULTS) - len(bad)}/{len(H.RESULTS)} contrôles réussis")
    sys.exit(1 if bad else 0)
