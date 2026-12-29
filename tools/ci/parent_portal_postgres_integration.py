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
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from fastapi.testclient import TestClient

os.environ["EDUSYNC_PUSH_PROVIDER"] = "fake"          # before the application reads its settings, once for all the parts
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
    check("la caisse, souvent secrétariat aussi, donne les codes", as_(actor_for("CAISSIER", A["id"])).get(BASE + "/classes").json().get("can_give_codes") is True)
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

    choice = {"payments": True, "bulletins": True, "attendance": False, "conduct": True, "homework": False, "bulletin_rule": "PAID_MONTHS"}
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
    choose = lambda **k: as_(admin).put(BASE + "/settings", json={"payments": True, "bulletins": True, "attendance": True, "conduct": True, "homework": True, "bulletin_rule": "FREE", **k})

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
    check("l’enfant d’une autre famille n’existe pas pour lui", [get(p, other).status_code for p in ("news", "payments", "results", "homework", "presence", "conduct")] == [404] * 6)
    check("un numéro d’élève inventé non plus", get("payments", uuid.uuid4()).status_code == 404)

    sql("INSERT INTO pedagogy_class_links(class_id,school_id,ref_class_code) VALUES(:c,:s,'1CG')", c=sec, s=A["id"])
    ref = one("SELECT ref_class_code FROM pedagogy_class_links WHERE class_id=:c", c=sec)[0]
    prog, courses = uuid.uuid4(), [x[0] for x in sql("SELECT course_code FROM ref_programme_lines WHERE class_code='1CG' ORDER BY course_code LIMIT 2")]
    sql("INSERT INTO pedagogy_programmes(id,school_id,academic_year_id,ref_class_code,structure,status,validated_at) VALUES(:i,:s,:y,:r,'SEMESTRIEL','VALIDATED',now())", i=prog, s=A["id"], y=A["year"], r=ref)
    for n, course in enumerate(courses):
        sql("""INSERT INTO pedagogy_programme_lines(programme_id,school_id,course_code,sort_order,source,mandatory,semester_structure,calculable,has_exam,max_p1,max_p2,max_ex1,max_p3,max_p4,max_ex2,max_p5,max_p6,max_ex3)
               VALUES(:p,:s,:k,:n,'OFFICIEL',true,true,true,true,10,10,20,10,10,20,0,0,0)""", p=prog, s=A["id"], k=course, n=n + 1)
        for period, value in (("P1", 3 + 5 * n), ("P2", 1)):
            sql("""INSERT INTO pedagogy_grades(school_id,academic_year_id,class_id,student_id,course_code,period_code,status,value,max_value,entered_by)
                   VALUES(:s,:y,:c,:p,:k,:per,'NOTE',:v,10,:m)""", s=A["id"], y=A["year"], c=sec, p=child, k=course, per=period, v=value, m=admin.membership_id)
    check("des cotes saisies mais pas proclamées : le parent ne voit rien", get("results").json() == {"kept_back": None, "columns": [], "bulletin": False}, get("results").text[:300])
    snap = {"results": [{"student_id": str(child), "status": "CLASSE", "total": 11, "maximum": 20, "percent": "55.0", "place": 2, "missing": [], "success": True},
                        {"student_id": str(other), "status": "CLASSE", "total": 12, "maximum": 20, "percent": "60.0", "place": 1, "missing": [], "success": True, "name": "DISCRET"}]}
    sql("INSERT INTO pedagogy_proclamations(school_id,academic_year_id,class_id,column_code,snapshot,classified,non_classified) VALUES(:s,:y,:c,'P1',CAST(:j AS jsonb),2,0)",
        s=A["id"], y=A["year"], c=sec, j=json.dumps(snap))
    r = get("results")
    c = (r.json().get("columns") or [{}])[0]
    check("proclamé : place, pourcentage, échec et conseils", c.get("place") == 2 and c.get("percent") == "55,0" and len(c.get("failures", [])) == 1 and len(c.get("advice", [])) == 3, r.text[:600])
    import io as _io
    from pypdf import PdfReader
    pdf = get("bulletin.pdf")
    text = PdfReader(_io.BytesIO(pdf.content)).pages[0].extract_text() if pdf.status_code == 200 else pdf.text
    check("le bulletin de son enfant : une page, la copie de la famille", r.json()["bulletin"] and pdf.status_code == 200 and pdf.headers["content-type"] == "application/pdf"
          and len(PdfReader(_io.BytesIO(pdf.content)).pages) == 1 and "Copie pour la famille" in text and "DISCRET" not in text, text[:300])
    check("le bulletin d’un autre enfant n’existe pas pour lui", get("bulletin.pdf", other).status_code == 404)
    check("la 2e période, pas proclamée, reste cachée ; aucun autre élève", len(r.json()["columns"]) == 1 and "DISCRET" not in r.text and str(other) not in r.text)
    choose(bulletin_rule="PAID_MONTHS")
    r = get("results").json()
    check("école qui l’exige : résultats retenus, le parent sait pourquoi", r["columns"] == [] and r["kept_back"]["labels"] == ["Mois passé"], r)
    kept = get("bulletin.pdf")
    check("le bulletin est retenu lui aussi, avec le mois à payer", kept.status_code == 403 and "Mois passé" in kept.text, kept.text[:200])
    sql("UPDATE finance_charges SET paid_amount=20000 WHERE id=:i", i=charges["Mois passé"])
    check("mois passé payé : les résultats s’ouvrent seuls", len(get("results").json()["columns"]) == 1 and get("bulletin.pdf").status_code == 200)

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
    HW = "/api/v1/pedagogy/homework"
    prof, colleague = actor_for("ENSEIGNANT", A["id"]), actor_for("ENSEIGNANT", A["id"])
    sql("INSERT INTO pedagogy_teaching_assignments(class_id,course_code,school_id,membership_id) VALUES(:c,:k,:s,:m)", c=sec, k=courses[0], s=A["id"], m=prof.membership_id)
    def give(who, course=courses[0], due=1, body="Exercices 3 et 4", key=None, **head_):
        return as_(who).post(HW, headers={"Idempotency-Key": key or uuid.uuid4().hex, **head_}, json={"class_id": str(sec), "course_code": course, "body": body, "due_on": str(today + timedelta(days=due))})
    k = uuid.uuid4().hex
    r = give(prof, key=k)
    check("l’enseignant donne un devoir dans son cours ; le même envoi rejoué n’en crée qu’un", r.status_code == 201 and give(prof, key=k).json() == r.json() and len(as_(prof).get(HW + "/mine").json()["items"]) == 1, r.text)
    check("pas dans le cours d’un autre, pas pour le jour même, pas sans texte", [give(prof, courses[1]).status_code, give(colleague).status_code, give(prof, due=0).status_code, give(prof, body=" ").status_code] == [403, 403, 422, 422])
    check("la caisse ne donne pas de devoir", give(actor_for("CAISSIER", A["id"])).status_code == 403)
    d = get("homework").json()
    check("le parent lit le devoir de la classe de son enfant", [t["body"] for x in d["to_do"] for t in x["tasks"]] == ["Exercices 3 et 4"] and d["over"] == [], d)
    before = give(prof, due=0, body="Écrit hier sans réseau", **{"X-EduSync-Replay": "outbox", "X-EduSync-Made-At": (datetime.now(timezone.utc) - timedelta(days=1)).isoformat()})
    check("écrit hier sans réseau pour aujourd’hui : accepté, et déjà passé pour le parent", before.status_code == 201 and len(get("homework").json()["over"]) == 1, before.text)
    check("un collègue ne retire pas ce devoir", as_(colleague).post(f"{HW}/{r.json()['id']}/withdraw").status_code == 404)
    check("retiré : le parent ne le voit plus", as_(prof).post(f"{HW}/{r.json()['id']}/withdraw").status_code == 201 and get("homework").json()["to_do"] == [])
    choose(homework=False)
    check("devoirs fermés par l’école : refusés au parent", get("homework").status_code == 403)
    check("accueil : l’essentiel", {"ABSENT", "RESULTS"} <= {n["kind"] for n in get("news").json()["items"]}, get("news").text[:300])
    choose(payments=False, attendance=False)
    check("partie fermée par l’école : refusée par le serveur", [get(p).status_code for p in ("payments", "presence", "results", "conduct")] == [403, 403, 200, 200])
    sql("UPDATE family_guardians SET active=false WHERE guardian_id IN (SELECT guardian_id FROM parent_links WHERE school_id=:s) AND family_id=(SELECT family_id FROM students WHERE id=:p)", s=A["id"], p=child)
    check("il n’est plus responsable de la famille : fermé tout de suite", get("results").status_code == 404)


def notices(A: dict, B: dict) -> None:
    """The worker tells the parents by itself, with its own least-privilege connection; the school writes and invites."""
    print("\n== Portail parents : avis, messages, convocations")
    from edusync.bootstrap.settings import Settings, worker_url
    from edusync.modules.communications import parents as W
    from sqlalchemy import create_engine
    from sqlalchemy import text as sqltext
    cfg, sec = Settings(), A["classes"]["SECONDAIRE"]
    engine = create_engine(worker_url(cfg))
    rung, urgent = [], []

    class Phones:
        async def send_push(self, *, token, title, body, link, data):
            from edusync.shared.messaging.ports import INVALID_TOKEN, SENT, SendResult
            rung.append((token, title, body, link)); urgent.append(data.get("urgent"))
            return SendResult(INVALID_TOKEN if token.startswith("dead-") else SENT, provider_message_id="x")
    W.build_push_provider = lambda _: Phones()
    sql("UPDATE academic_years SET status='ACTIVE',start_date=current_date-100,end_date=current_date+100 WHERE id IN (:a,:b)", a=A["year"], b=B["year"])
    module(A["id"]); module(A["id"], "ACADEMIC")
    child, enrollment = D.pupil(A, "SECONDAIRE", "PAYEUR")
    brother = D.pupil(A, "SECONDAIRE", "FRERE")[0]
    stranger, stranger_enrollment = D.pupil(A, "SECONDAIRE", "SANSPORTAIL")
    sql("UPDATE students SET family_id=(SELECT family_id FROM students WHERE id=:a) WHERE id=:b", a=child, b=brother)
    tel = number()
    g = parent(A, child, "Papa PAYEUR", tel)
    admin = actor_for("ADMIN_SYSTEME_ECOLE", A["id"])
    code = as_(admin).post(f"{BASE}/classes/{sec}/codes", json={"student_ids": [str(child)]}).json()["papers"][0]["code"]
    phone = phone_client()
    head = bearer(enter(phone, tel, code))

    cash = uuid.uuid4()
    sql("INSERT INTO finance_cash_sessions(id,school_id,membership_id,business_date) VALUES(:i,:s,:m,current_date)", i=cash, s=A["id"], m=admin.membership_id)

    def pay(who, receipt, key=None, at="now()"):
        i = uuid.uuid4()
        sql(f"""INSERT INTO finance_payments(id,school_id,enrollment_id,cash_session_id,actor_user_id,amount,currency,receipt_number,idempotency_key,created_at)
                VALUES(:i,:s,:e,:c,:u,45000,'CDF',:r,:k,{at})""", i=i, s=A["id"], e=who, c=cash, u=admin.user_id, r=receipt, k=key or str(i))
        return i
    told = lambda kind=None: [r[0] for r in sql("SELECT body FROM parent_notices WHERE guardian_id=:g AND (CAST(:k AS text) IS NULL OR kind=:k) ORDER BY created_at", g=g, k=kind)]
    sql("DELETE FROM parent_notice_progress")          # as on the day the service starts
    pay(enrollment, "R-ANCIEN")
    W.tell_parents(cfg, engine)
    check("mise en route : aucun ancien paiement n’est annoncé", told() == [], told())
    check("configuration des notifications pour ce téléphone", phone.get(ME + "/push", headers=head).json()["provider"] in ("fake", "disabled"))
    token = "tel-" + "a" * 40
    r = phone.put(ME + "/push", headers=head, json={"token": token})
    check("le téléphone accepte les notifications", r.status_code == 204, r.text)
    check("le jeton du téléphone est illisible dans la base", token not in str(one("SELECT to_jsonb(d) FROM parent_devices d WHERE revoked_at IS NULL")))

    first = pay(enrollment, "R-0001"); pay(stranger_enrollment, "R-0002")
    W.tell_parents(cfg, engine)
    check("paiement validé : le parent est averti tout de suite", any("45 000 FC" in b and "R-0001" in b for b in told("PAYMENT")), told())
    check("seulement son enfant", "R-0002" not in str(told()) and one("SELECT count(*) FROM parent_notices WHERE student_id=:p", p=stranger)[0] == 0)
    check("le téléphone sonne, sans nom ni montant sur l’écran verrouillé", rung and rung[-1][0] == token and rung[-1][3] == f"/parents?enfant={child}&voir=payments&recu={first}" and urgent[-1] == "1" and not any("45" in t + b or "PAYEUR" in t + b for _, t, b, _ in rung), [(first, urgent), [(x[3][-36:], x[1]) for x in rung]])
    slip = lambda p, who=child: phone.get(f"{ME}/children/{who}/receipts/{p}.pdf", headers=head)
    r = slip(first)
    check("un toucher : le reçu de ce paiement s’ouvre", r.status_code == 200 and r.content[:4] == b"%PDF" and "no-store" in r.headers["cache-control"], (r.status_code, r.headers.get("cache-control"), r.content[:4]))
    other_receipt = one("SELECT id FROM finance_payments WHERE receipt_number='R-0002' AND school_id=:s", s=A["id"])[0]
    check("jamais le reçu d’une autre famille, ni sous le nom de son enfant, ni inventé", [slip(other_receipt).status_code, slip(other_receipt, stranger).status_code, slip(uuid.uuid4()).status_code, slip(first, brother).status_code] == [404] * 4)
    check("sans se connecter : refusé", phone_client().get(f"{ME}/children/{child}/receipts/{first}.pdf").status_code == 401)
    n, rings = len(told()), len(rung)
    W.tell_parents(cfg, engine); W.tell_parents(cfg, engine)
    check("jamais deux fois le même avis", (len(told()), len(rung)) == (n, rings), (told(), rung))
    sql("""INSERT INTO finance_payment_reversals(school_id,payment_id,reversal_type,amount,currency,reason,authority,business_date,performed_by)
           VALUES(:s,:p,'ANNULATION',45000,'CDF','mauvais élève','SUPERVISOR',current_date,:u)""", s=A["id"], p=first, u=admin.user_id)
    W.tell_parents(cfg, engine)
    check("reçu annulé : le parent le sait", len(told("PAYMENT_CANCELLED")) == 1, told())
    check("un reçu annulé ne s’ouvre plus", slip(first).status_code == 404 and "annulé" in slip(first).text)
    wrong = pay(stranger_enrollment, "R-0003")
    pay(enrollment, "R-0004", key=f"reassign:{wrong}", at="now()-interval '3 days'")
    sql("""INSERT INTO finance_payment_reversals(school_id,payment_id,reversal_type,amount,currency,reason,authority,business_date,performed_by)
           VALUES(:s,:p,'ANNULATION',45000,'CDF','mauvais élève','SUPERVISOR',current_date,:u)""", s=A["id"], p=wrong, u=admin.user_id)
    W.tell_parents(cfg, engine)
    check("reçu remis au bon élève : son parent est averti", any("R-0004" in b for b in told("PAYMENT")), told())

    def call(back, marks, ago):
        roll = uuid.uuid4()
        sql(f"""INSERT INTO attendance_rolls(id,school_id,academic_year_id,class_id,day,moment,taken_by,taken_at,created_at)
               VALUES(:i,:s,:y,:c,current_date-{back},'ENTRY',:u,now(),now()-interval '{ago} minutes')""", i=roll, s=A["id"], y=A["year"], c=sec, u=admin.user_id)
        for who, status in marks.items():
            sql("INSERT INTO attendance_marks(roll_id,school_id,student_id,status) VALUES(:r,:s,:p,:t)", r=roll, s=A["id"], p=who, t=status)
        return roll
    sql("INSERT INTO attendance_excuses(school_id,student_id,starts_on,ends_on,reason,created_by) VALUES(:s,:p,current_date-1,current_date-1,'SICK',:u)", s=A["id"], p=brother, u=admin.user_id)
    fresh = call(0, {child: "ABSENT"}, 1)
    call(1, {child: "ABSENT", brother: "ABSENT"}, 12)
    W.tell_parents(cfg, engine)
    check("absence : dix minutes pour corriger l’appel, puis l’avis ; le motif connu n’alarme pas", len(told("ABSENCE")) == 1, told("ABSENCE"))
    sql("UPDATE attendance_marks SET status='LATE' WHERE roll_id=:r", r=fresh)
    sql("UPDATE attendance_rolls SET created_at=now()-interval '11 minutes' WHERE id=:r", r=fresh)
    sql("""INSERT INTO pedagogy_proclamations(school_id,academic_year_id,class_id,column_code,snapshot,classified,non_classified,proclaimed_at)
           VALUES(:s,:y,:c,'P1','{"results":[]}',2,0,now()-interval '11 minutes')""", s=A["id"], y=A["year"], c=sec)
    W.tell_parents(cfg, engine)
    check("proclamation : un avis par enfant, sans les points", len(told("RESULTS")) == 2 and all("sortis" in b for b in told("RESULTS")), told("RESULTS"))
    check("retard : le parent est averti par le système, une seule fois", len(told("LATE")) == 1 and "en retard" in told("LATE")[0] and len(told("ABSENCE")) == 1, told())
    allowed = lambda q: _refused(engine, sqltext(q))
    check("le service d’envoi ne lit ni cotes, ni téléphones, ni mots de passe", all(allowed(q) for q in ("SELECT value FROM pedagogy_grades", "SELECT phone FROM guardians",
          "SELECT password_hash FROM parent_accounts", "SELECT snapshot FROM pedagogy_proclamations", "UPDATE finance_payments SET amount=1", "SELECT note FROM finance_family_contacts", "UPDATE finance_charges SET paid_amount=1", "SELECT reason FROM finance_decisions")))

    boss, teacher = actor_for("DIRECTEUR_DISCIPLINE", A["id"]), actor_for("ENSEIGNANT", A["id"])
    url = f"{BASE}/classes/{sec}/messages"
    both = [str(child), str(brother)]
    msg = lambda who=boss, **k: as_(who).post(url, json={"student_ids": both, "text": "La réunion des parents commence à 9 h.", "sending": str(uuid.uuid4()), **k})
    r = as_(boss).get(BASE + "/classes").json()
    check("directeur de discipline : écrit, mais ne donne pas de code", r["can_write"] and not r["can_give_codes"] and as_(boss).post(f"{BASE}/classes/{sec}/codes", json={"student_ids": both}).status_code == 403)
    check("un enseignant n’écrit pas aux parents", msg(teacher).status_code == 403)
    lead = actor_for("DIRECTION_SECTION", A["id"], scope=("SECTION", "PRIMAIRE"))
    check("un directeur de section : ses classes seulement", msg(lead).status_code == 403)
    same = str(uuid.uuid4())
    r1, r2 = msg(sending=same), msg(sending=same)
    check("message : une fois par parent, même avec deux enfants ou un double envoi", r1.status_code == r2.status_code == 200 and r1.json()["sent"] == 1 and len(told("MESSAGE")) == 1, r1.text)
    soon = str(date.today() + timedelta(days=2))
    r = msg(student_ids=[str(child)], text="retards répétés", meet_on=soon, meet_at="09:30")
    check("convocation : jour, heure, motif, formule polie", r.status_code == 200 and "9 h 30" in told("SUMMONS")[0] and "Nous vous prions" in told("SUMMONS")[0], r.text)
    check("date passée ou heure oubliée : refusé", [msg(text="retards", meet_on=str(date.today() - timedelta(days=1)), meet_at="09:30").status_code, msg(text="retards", meet_on=soon).status_code] == [422, 422])
    r = msg(student_ids=[str(stranger)])
    check("parent pas encore entré : on le dit, rien n’est envoyé", r.status_code == 422 and "portail" in r.text, r.text)
    got = phone.get(ME + "/letters", headers=head).json()["items"]
    check("le parent lit le message et la convocation, avec le nom de l’école", [x["kind"] for x in got] == ["SUMMONS", "MESSAGE"] and all(x["school"] and not x["read"] for x in got), got)
    check("« J’ai lu »", phone.post(f"{ME}/letters/{got[0]['id']}/read", headers=head).status_code == 204 and phone.get(ME + "/letters", headers=head).json()["items"][0]["read"])
    list_ = as_(boss).get(BASE + "/messages").json()["items"]
    check("l’école voit qui a lu", {x["kind"]: (x["parents"], x["read"]) for x in list_} == {"SUMMONS": (1, 1), "MESSAGE": (1, 0)}, list_)
    check("une direction ne voit que les envois de sa section", as_(lead).get(BASE + "/messages").json()["items"] == [])

    whole = lambda who=boss, **k: as_(who).post(BASE + "/announcements", json={"class_ids": [str(sec)], "text": "Pas de cours lundi : journée pédagogique.", "sending": str(uuid.uuid4()), **k})
    count = lambda who=boss: as_(who).post(BASE + "/announcements/audience", json={"class_ids": [str(sec)]})
    before = len(told("MESSAGE"))
    r = count()
    check("communiqué : d’abord combien de parents, sans rien envoyer", r.status_code == 200 and r.json()["parents"] == 1 and r.json()["pupils_without"] >= 1 and len(told("MESSAGE")) == before, r.text)
    same = str(uuid.uuid4())
    r1, r2 = whole(sending=same), whole(sending=same)
    check("communiqué : une fois par parent, même avec deux enfants et un double envoi", r1.status_code == r2.status_code == 200 and len(told("MESSAGE")) == before + 1, (r1.text, r2.text))
    check("le parent lit « Communiqué de l’école »", phone.get(ME + "/letters", headers=head).json()["items"][0]["title"] == "Communiqué de l’école")
    check("ni un enseignant, ni une autre section, ni une classe d’une autre école", [whole(teacher).status_code, count(teacher).status_code, whole(lead).status_code, count(lead).status_code, whole(class_ids=[str(B["classes"]["SECONDAIRE"])]).status_code] == [403] * 5)

    from edusync.modules.communications.worker import dispatch_pending
    sql("INSERT INTO communication_settings(school_id,enabled,sms_enabled,email_enabled) VALUES(:s,true,false,false) ON CONFLICT(school_id) DO UPDATE SET enabled=true,push_enabled=true", s=A["id"])
    head_ = actor_for("PREFET_ETUDES", A["id"])
    note = lambda path, **k: as_(head_).post("/api/v1/communications/" + path, json={"audience_type": "CLASS", "audience_ref": str(sec), "channels": ["PUSH"], "body": "Remise des bulletins vendredi à 10 h.", "idempotency_key": "essai-communique-1", **k})
    r, before, rings = note("preview"), len(told("MESSAGE")), len(rung)
    check("écran Communication : on voit combien de parents ont l’application", r.status_code == 200 and r.json()["push_parents"] == 1 and r.json()["recipients"] >= 1, r.text)
    r1, r2 = note("send"), note("send")
    dispatch_pending(cfg, engine); W.tell_parents(cfg, engine)
    check("écran Communication : le téléphone du parent sonne, une seule fois", r1.status_code == r2.status_code == 200 and len(told("MESSAGE")) == before + 1 and any(t.startswith("Communiqué de l’école") for _, t, _, _ in rung[rings:]), (r1.text, r2.text, rung[rings:]))
    r = note("send", audience_type="INDIVIDUAL", audience_ref=str(stranger), idempotency_key="essai-communique-2")
    check("aucun parent dans l’application : on le dit, rien ne part", r.status_code in (409, 422), r.text)

    module(B["id"])
    other = D.pupil(B, "SECONDAIRE", "AUTRE")[0]
    tel2 = number()
    parent(B, other, "Maman AUTRE", tel2)
    c2 = as_(actor_for("ADMIN_SYSTEME_ECOLE", B["id"])).post(f"{BASE}/classes/{B['classes']['SECONDAIRE']}/codes", json={"student_ids": [str(other)]}).json()["papers"][0]["code"]
    p2 = phone_client(); h2 = bearer(enter(p2, tel2, c2))
    check("le message d’une autre famille n’existe pas", p2.get(ME + "/letters", headers=h2).json()["items"] == [] and p2.post(f"{ME}/letters/{got[1]['id']}/read", headers=h2).status_code == 404)
    p2.put(ME + "/push", headers=h2, json={"token": token})
    before = len(rung); pay(enrollment, "R-0005"); W.tell_parents(cfg, engine)
    check("un téléphone passé à un autre parent ne reçoit plus rien du premier", len(rung) == before and any("R-0005" in b for b in told()), rung[before:])
    phone.put(ME + "/push", headers=head, json={"token": "dead-" + "b" * 40})
    pay(enrollment, "R-0006"); W.tell_parents(cfg, engine)
    check("téléphone disparu : oublié", one("SELECT count(*) FROM parent_devices WHERE revoked_reason='INVALID_TOKEN'")[0] >= 1)
    phone.put(ME + "/push", headers=head, json={"token": "neuf-" + "c" * 40})
    phone.post(ME + "/logout")
    before = len(rung); pay(enrollment, "R-0007"); W.tell_parents(cfg, engine)
    check("déconnecté : ce téléphone se tait", len(rung) == before)


def reminders(A: dict, B: dict) -> None:
    """« C'est le système lui-même qui signale » : the fees, on the evenings the school chose."""
    print("\n== Portail parents : rappels automatiques des frais")
    from datetime import datetime

    from edusync.bootstrap.settings import Settings, worker_url
    from edusync.modules.communications import parents as W
    from sqlalchemy import create_engine
    engine, sec = create_engine(worker_url(Settings())), A["classes"]["SECONDAIRE"]
    sql("UPDATE academic_years SET status='ACTIVE',start_date=current_date-100,end_date=current_date+200 WHERE id IN (:a,:b)", a=A["year"], b=B["year"])
    module(A["id"]); module(A["id"], "ACADEMIC")
    admin, boss = actor_for("ADMIN_SYSTEME_ECOLE", A["id"]), actor_for("DIRECTEUR_DISCIPLINE", A["id"])
    fee, start = uuid.uuid4(), date.today().replace(day=1)
    before, later = start - timedelta(days=1), (start + timedelta(days=95)).replace(day=1)
    sql("INSERT INTO fee_types(id,school_id,code,label,periodicity,default_currency,regulatory,enabled) VALUES(:i,:s,'RAPPEL','Minerval','MONTHLY','CDF',false,true)", i=fee, s=A["id"])
    schedules = {}

    def owes(enrollment, label, due, amount=45000, paid=0):
        i = uuid.uuid4()
        if (label, due) not in schedules:
            schedules[label, due] = uuid.uuid4()
            sql("""INSERT INTO fee_schedules(id,school_id,academic_year_id,class_id,fee_type_id,period_code,period_label,period_order,due_date,amount,currency)
                   VALUES(:i,:s,:y,:c,:f,:p,:l,:o,:d,45000,'CDF')""", i=schedules[label, due], s=A["id"], y=A["year"], c=sec, f=fee, p=f"{due.month:02d}", l=label, o=len(schedules), d=due)
        sql("""INSERT INTO finance_charges(id,school_id,enrollment_id,label,currency,net_amount,paid_amount,periodicity,period_label,period_order,due_date,fee_type_id,schedule_id)
               VALUES(:i,:s,:e,:l,'CDF',:a,:p,'MONTHLY',:l,1,:d,:f,:sch)""", i=i, s=A["id"], e=enrollment, l=label, a=amount, p=paid, d=due, f=fee, sch=schedules[label, due])
        return i
    pupils, phones = {}, {}
    for name in ("DOIT", "PAYE", "PROMIS", "PLUSTARD"):
        student, enrollment = D.pupil(A, "SECONDAIRE", name)
        phones[name] = number(); g = parent(A, student, f"Maman {name}", phones[name])
        code = as_(admin).post(f"{BASE}/classes/{sec}/codes", json={"student_ids": [str(student)]}).json()["papers"][0]["code"]
        c = phone_client(); pupils[name] = (student, enrollment, g, c, bearer(enter(c, phones[name], code)))
    owes(pupils["DOIT"][1], "Mois passé", before); owes(pupils["DOIT"][1], "Plus tard", later)
    owes(pupils["PAYE"][1], "Mois passé", before, paid=45000)
    owes(pupils["PROMIS"][1], "Mois passé", before); owes(pupils["PLUSTARD"][1], "Plus tard", later)
    sql("""INSERT INTO finance_family_contacts(school_id,academic_year_id,family_id,outcome,promised_on,created_by)
           SELECT :s,:y,family_id,'PROMISE',current_date+190,:u FROM students WHERE id=:p""", s=A["id"], y=A["year"], u=admin.user_id, p=pupils["PROMIS"][0])

    got = as_(admin).get(BASE + "/reminders").json()
    check("éteint au départ, avec les dates habituelles et les phrases à relire", got["on"] is False and (got["reminder_day"], got["stop_day"]) == (25, 5) and got["next"] and "Moïse KALENGA" in got["next"][0]["body"], got)
    choice = {"on": True, "reminder_day": 20, "stop_day": 5, "turns_away": True}
    check("la discipline ne règle pas les rappels", as_(boss).put(BASE + "/reminders", json=choice).status_code == 403)
    check("jour impossible refusé", as_(admin).put(BASE + "/reminders", json={**choice, "reminder_day": 31}).status_code == 422)
    tried = as_(admin).get(BASE + "/reminders", params={"stop_day": 8}).json()
    check("essayer une date ne l’enregistre pas", tried["stop_day"] == 8 and as_(admin).get(BASE + "/reminders").json()["stop_day"] == 5)
    at = lambda on, hour=17: datetime.fromisoformat(f"{on}T{hour:02d}:30:00")
    sent = lambda: sorted(r[0] for r in sql("SELECT st.last_name FROM parent_notices n JOIN students st ON st.id=n.student_id WHERE n.school_id=:s AND n.kind='FEES'", s=A["id"]))
    first = got["next"][0]["on"]
    W.remind_schools(engine, at(first))          # its count is for every school of the base: only this one is looked at
    check("tant que l’école n’a pas allumé, rien ne part", sent() == [])
    r = as_(admin).put(BASE + "/reminders", json=choice)
    check("l’école allume", r.status_code == 200 and r.json()["on"], r.text)
    eve = next(n["on"] for n in r.json()["next"] if n["step"] == "EVE")
    check("jamais le matin ni la nuit", W.remind_schools(engine, at(eve, 9)) == W.remind_schools(engine, at(eve, 22)) == 0 and sent() == [])
    n = W.remind_schools(engine, at(eve)), W.remind_schools(engine, at(eve))
    check("la veille au soir : celui qui doit, et lui seul ; une seule fois", n == (1, 0) and sent() == ["DOIT"], (n, sent()))
    c, head = pupils["DOIT"][3:]
    box = c.get(ME + "/letters", headers=head).json()["items"]
    check("le parent lit le mois, le montant et quoi faire, sans le mois à venir", len(box) == 1 and all(p in box[0]["body"] for p in ("Mois passé (45 000 FC)", "garder l’enfant à la maison", "régulariser")) and "Plus tard" not in box[0]["body"], box)
    check("« J’ai lu » marche aussi pour un rappel", c.post(f"{ME}/letters/{box[0]['id']}/read", headers=head).status_code == 204)
    seen = [m for m in as_(boss).get(BASE + "/messages").json()["items"] if m["kind"] == "FEES"]
    check("l’école voit le rappel parti et combien ont lu, sans la dette d’une famille", len(seen) == 1 and (seen[0]["parents"], seen[0]["read"], seen[0]["sender"]) == (1, 1, None) and "45" not in seen[0]["body"], seen)
    cash, pay = uuid.uuid4(), uuid.uuid4()
    sql("INSERT INTO finance_cash_sessions(id,school_id,membership_id,business_date) VALUES(:i,:s,:m,current_date)", i=cash, s=A["id"], m=admin.membership_id)
    sql("""INSERT INTO finance_payments(id,school_id,enrollment_id,cash_session_id,actor_user_id,amount,currency,receipt_number,idempotency_key)
           VALUES(:i,:s,:e,:c,:u,45000,'CDF','R-RAPPEL',:k)""", i=pay, s=A["id"], e=pupils["DOIT"][1], c=cash, u=admin.user_id, k=str(pay))
    check("dès le paiement, le rappel disparaît du téléphone", c.get(ME + "/letters", headers=head).json()["items"] == [])
    module(B["id"])
    check("une autre école garde ses propres choix", as_(actor_for("ADMIN_SYSTEME_ECOLE", B["id"])).get(BASE + "/reminders").json()["on"] is False)


def _refused(engine, query) -> bool:
    from sqlalchemy.exc import ProgrammingError
    try:
        with engine.connect() as c:
            c.execute(query)
        return False
    except ProgrammingError:
        return True


if __name__ == "__main__":
    part = os.environ.get("PARENT_PART", "")          # "account", "file", "notices" or "reminders" to run one part; nothing = all (CI)
    if part in ("", "account"):
        run(school("PA"), school("PB"))
    if part in ("", "file"):
        file(school("PC"))
    if part in ("", "notices"):
        notices(school("PD"), school("PE"))
    if part in ("", "reminders"):
        reminders(school("PF"), school("PG"))
    bad = [n for s, n in H.RESULTS if s == "FAIL"]
    print(f"\n{len(H.RESULTS) - len(bad)}/{len(H.RESULTS)} contrôles réussis")
    sys.exit(1 if bad else 0)
