"""Organisations, step 1 — real HTTP, real sign-ins, real PostgreSQL with its row-level rules (owner, 2026-12-26).

Two organisations (a private promoter, a coordination), four schools, people who sign in with a password. Checks: the
platform's rights and recent code, creation and replay, attaching and detaching, what the direction is told, the isolation of
the spaces (organisation, school, platform), the change of space, a withdrawn member, a suspended organisation, the second
factor, and what the school's own database role may read.

    python tools/local/isolated_db.py env <db> -- ../.venv/Scripts/python.exe ../tools/ci/organisations_postgres_integration.py
CI=true, localhost only. Exits 1 on any FAIL.
"""
from __future__ import annotations

import io
import sys
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from three_roles_postgres_integration import APP, CLIENT, RESULTS, RUN, actor_for, check, one, school, sql  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import text  # noqa: E402
from edusync.bootstrap.dependencies import require_platform_actor, require_school_actor  # noqa: E402
from edusync.shared.application.context import ActorContext  # noqa: E402
from edusync.shared.infrastructure.security import hash_password  # noqa: E402

PLATFORM: dict[str, ActorContext] = {}
APP.dependency_overrides[require_platform_actor] = lambda: PLATFORM["actor"]
READ, MANAGE = "platform.organisations.read", "platform.organisations.manage"
SECRET = "Essai-Organisation-2026"
BASE = "/api/v1/platform/organisations"
AUTH = "/api/v1/auth"


def platform(caps: set[str], *, stepped_up: bool = True) -> ActorContext:
    uid, sid = uuid.uuid4(), uuid.uuid4()
    sql("INSERT INTO users(id,email,full_name,password_hash,active,version) VALUES(:i,:e,'Plateforme','x',true,1)", i=uid, e=f"pf-{uid.hex[:8]}@example.test")
    sql("""INSERT INTO user_device_sessions(id,user_id,token_hash,user_version,mfa_stepup_at)
           VALUES(:i,:u,:h,1,CASE WHEN :up THEN now() END)""", i=sid, u=uid, h=uuid.uuid4().hex + uuid.uuid4().hex, up=stepped_up)
    return ActorContext(user_id=uid, school_id=None, membership_id=None, permissions=frozenset(caps), session_id=sid)


def call(method: str, path: str = "", body: dict | None = None, *, key: str | None = None):
    headers = {"Idempotency-Key": key or f"org-{uuid.uuid4().hex}"} if method != "GET" else {}
    return CLIENT.request(method, BASE + path, json=body, headers=headers)


def account(tag: str) -> tuple[uuid.UUID, str]:
    uid, email = uuid.uuid4(), f"{tag}-{RUN.lower()}@example.test"
    sql("INSERT INTO users(id,email,full_name,password_hash,active,version) VALUES(:i,:e,:n,:p,true,1)", i=uid, e=email, n=tag.title(), p=hash_password(SECRET))
    return uid, email


def join(uid, school_id, role: str) -> None:
    mid = uuid.uuid4()
    sql("INSERT INTO school_memberships(id,school_id,user_id,active,version) VALUES(:i,:s,:u,true,1)", i=mid, s=school_id, u=uid)
    sql("""INSERT INTO rbac_assignments(user_id,school_id,membership_id,role_id,active) SELECT :u,:s,:m,id,true FROM rbac_roles
           WHERE code=:r AND school_id IS NULL""", u=uid, s=school_id, m=mid, r=role)


class Browser:
    """A person with their own cookies."""
    def __init__(self, email: str, password: str = SECRET):
        self.http, self.email, self.password, self.token = TestClient(APP, raise_server_exceptions=False), email, password, None

    def sign_in(self, **space):
        r = self.http.post(AUTH + "/login", json={"email": self.email, "password": self.password, **space})
        self.token = r.json().get("access_token") if r.status_code == 200 else None
        return r

    def get(self, path: str):
        return self.http.get("/api/v1" + path, headers={"Authorization": f"Bearer {self.token}"})

    def post(self, path: str, body: dict | None = None):
        r = self.http.post(AUTH + path, json=body or {})
        if r.status_code == 200 and r.json().get("access_token"):
            self.token = r.json()["access_token"]
        return r


def told(user_id) -> list[str]:
    return [f"{r[0]} | {r[1]}" for r in sql("SELECT title,body FROM notifications WHERE user_id=:u AND category='ORGANISATION' ORDER BY created_at", u=user_id)]


def as_school(school_id, query: str):
    """The same query on the school's own database role."""
    with APP.state.services.tenant_db.tenant_transaction(school_id=school_id) as conn:
        return conn.execute(text(query)).fetchall()


def refused_in_sql(school_id, query: str) -> bool:
    try:
        as_school(school_id, query)
    except Exception:  # noqa: BLE001 — the refusal of the database is what we want
        return True
    return False


def figures(inspector: Browser, mine: dict, other: dict) -> None:
    """The dashboard: exactly what the school itself reads, added up."""
    print("\n== Tableaux de bord")
    fam, prim = mine["families"]["PRIMAIRE"], mine["classes"]["PRIMAIRE"]
    sql("UPDATE school_classes SET reference_code='P1' WHERE id=:c", c=prim)
    pupils = []
    for i, gender in enumerate("FMMMM"):
        pid = uuid.uuid4(); pupils.append(pid)
        sql("INSERT INTO students(id,school_id,family_id,matricule,last_name,middle_name,first_name,gender) VALUES(:i,:s,:f,:m,'CHIFFRE','TEST',:n,:g)", i=pid, s=mine["id"], f=fam, m=f"ORG-{RUN}-{i}", n=str(i), g=gender)
        sql("INSERT INTO enrollments(id,school_id,student_id,academic_year_id,class_id) VALUES(:i,:s,:p,:y,:c)", i=uuid.uuid4(), s=mine["id"], p=pid, y=mine["year"], c=prim)
    for pid, what in ((pupils[1], "ABANDON"), (pupils[2], "TRANSFER"), (pupils[3], "ABANDON"), (pupils[3], "REINTEGRATE")):
        sql("INSERT INTO student_status_events(school_id,student_id,event_type,effective_date,reason,destination) VALUES(:s,:p,:t,'2026-10-05','essai',:d)", s=mine["id"], p=pid, t=what, d="Autre école" if what == "TRANSFER" else None)
    r = inspector.get("/organisation/figures")
    d = r.json()
    check("accueil : élèves, filles et garçons de toute l'organisation", r.status_code == 200 and d["total"]["pupils"] == {"girls": 3, "boys": 2, "total": 5}, r.text[:600])
    check("un abandon, un transfert ; l'élève revenu est compté", d["total"]["dropouts"]["total"] == 1 and d["total"]["transfers"]["total"] == 1 and d["total"]["dropout_rate"] == 14.3, d["total"])
    check("les écoles sans élève sont nommées, pas comptées à zéro", d["schools"] == 2 and len(d["missing"]) == 1 and "année" in d["missing"][0]["why"].lower(), d["missing"])
    check("par section et par niveau, avec le détail par école", [x["code"] for x in d["by_section"]] == ["PRIMAIRE", "SECONDAIRE"] and d["by_level"][0]["label"] == "1re primaire"
          and d["by_level"][0]["detail"][0]["code"] == str(mine["id"]), d["by_level"])
    check("au-dessus du seuil de 10 % : l'école est signalée", d["by_school"][0]["alarming"] is True and d["most_dropouts"][0]["code"] == str(mine["id"]))
    APP.dependency_overrides[require_school_actor] = lambda: actor_for("PREFET_ETUDES", mine["id"])
    own = CLIENT.get("/api/v1/effectifs/counts?group_by=section").json()["total"]
    check("mêmes chiffres que l'écran « Effectifs » de l'école", own["active"]["total"] == 5 and own["abandoned"]["total"] == 1 and own["enrolled"]["total"] == d["total"]["enrolled"]["total"], own)
    r = inspector.get(f"/organisation/schools/{mine['id']}/figures")
    check("une école : ses classes", r.status_code == 200 and len(r.json()["classes"]) == 2 and "CHIFFRE" not in r.text, r.text[:400])
    check("école d'une autre organisation : 404, écran et papier", all(inspector.get(f"/organisation/schools/{other['id']}/figures{x}").status_code == 404 for x in ("", ".pdf")))
    check("impression", all(inspector.get(p).content[:4] == b"%PDF" for p in ("/organisation/figures.pdf", f"/organisation/schools/{mine['id']}/figures.pdf")))
    check("sans connexion : refusé", CLIENT.get("/api/v1/organisation/figures").status_code in (401, 403))
    questions(inspector, mine, other, pupils, d)
    evolution(inspector, mine, other, pupils)


def questions(inspector: Browser, mine: dict, other: dict, pupils: list, d: dict) -> None:
    """« Combien d’élèves de ma province ont moins de 10 ans ? » (owner, 02/01/2027): the figures of the dashboard, asked in words."""
    print("\n== Questions sur plusieurs écoles")
    say = lambda text, path="/organisation/questions": inspector.http.post("/api/v1" + path, json={"question": text}, headers={"Authorization": f"Bearer {inspector.token}"})     # noqa: E731
    name = one("SELECT name FROM schools WHERE id=:s", s=mine["id"])[0]
    sql("UPDATE schools SET city='Lubumbashi',educational_province='Haut-Katanga 1' WHERE id=:s", s=mine["id"])
    for n, pid in enumerate(pupils):
        sql("UPDATE students SET birth_date=(current_date - make_interval(years=>:y))::date WHERE id=:i", y=8 + n, i=pid)
    a = say("Combien d'élèves avons-nous ?").json()
    check("le nombre du tableau de bord", a["understood"] and a["sentence"].startswith(f"{d['total']['pupils']['total']} élèves") and a["rows"][0]["title"] == name, a)
    check("aucun nom d’élève dans la réponse", "CHIFFRE" not in str(a), a)
    a = say("Combien d'élèves de ma province éducationnelle ont moins de 10 ans ?").json()
    check("par âge : compté dans la base, sans nom", a["understood"] and a["sentence"].startswith("1 élève") and "CHIFFRE" not in str(a), a)
    check("les écoles d’une ville", [r["title"] for r in say("quelles écoles à Lubumbashi ?").json()["rows"]] == [name])
    a = say("quelle école a le plus d'abandons ?").json()
    check("l’école qui perd le plus d’élèves", a["rows"][0]["title"] == name and a["rows"][0]["value"] == "1", a)
    a = say("quel est le taux de recouvrement ?").json()
    check("une coordination ne voit pas l’argent, même en le demandant", a["understood"] is False and "FC" not in str(a["sentence"]), a)
    check("une école d’une autre organisation n’existe pas ici", one("SELECT name FROM schools WHERE id=:s", s=other["id"])[0] not in str(say("liste des écoles").json()["rows"]))
    check("la réponse s’imprime", say("liste des écoles", "/organisation/questions/print").content[:4] == b"%PDF")
    check("ce qui n’a pas de réponse ne s’imprime pas", say("combien de piscines", "/organisation/questions/print").status_code == 422)
    check("sans connexion : refusé", CLIENT.post("/api/v1/organisation/questions", json={"question": "liste des écoles"}).status_code in (401, 403))
    keep = APP.dependency_overrides.get(require_platform_actor)
    team = lambda *rights: APP.dependency_overrides.__setitem__(require_platform_actor, lambda: platform(set(rights)))                # noqa: E731
    try:
        team("platform.schools.read")
        r = CLIENT.post("/api/v1/platform/questions/ask", json={"question": "combien d'écoles avons-nous ?"})
        n = one("SELECT count(*) FROM schools WHERE status<>'DISABLED'")[0]
        check("la plateforme : toutes les écoles", r.status_code == 200 and len(r.json()["rows"]) == n, (n, r.text[:300]))
        r = CLIENT.post("/api/v1/platform/questions/ask", json={"question": "combien est entré aujourd'hui ?"})
        check("et jamais l’argent d’une école", r.json()["understood"] is False, r.text[:300])
        team("platform.audit.read")
        check("sans le droit de voir les écoles : refusé", CLIENT.post("/api/v1/platform/questions/ask", json={"question": "combien d'écoles"}).status_code == 403)
    finally:
        APP.dependency_overrides.pop(require_platform_actor, None) if keep is None else APP.dependency_overrides.__setitem__(require_platform_actor, keep)


def evolution(inspector: Browser, mine: dict, other: dict, pupils: list) -> None:
    """This year beside last year, through the real space of a coordination."""
    print("\n== D'une année à l'autre")
    r = inspector.get("/organisation/evolution")
    check("sans année précédente : nommée, jamais comparée à zéro", r.status_code == 200 and r.json()["years"] == [] and "Pas d’année précédente dans EduSync" in {m["why"] for m in r.json()["missing"]}, r.text[:500])
    yid, cls, sec, fam = uuid.uuid4(), uuid.uuid4(), mine["sections"]["PRIMAIRE"], mine["families"]["PRIMAIRE"]
    sql("INSERT INTO academic_years(id,school_id,code,label,start_date,end_date,status) VALUES(:i,:s,'2025-2026','2025-2026','2025-09-01','2026-07-01','CLOSED')", i=yid, s=mine["id"])
    sql("INSERT INTO school_classes(id,school_id,academic_year_id,section_id,reference_code,code,label) VALUES(:i,:s,:y,:x,'M3','M3','M3')", i=cls, s=mine["id"], y=yid, x=sec)
    gone = uuid.uuid4()
    sql("INSERT INTO students(id,school_id,family_id,matricule,last_name,middle_name,first_name,gender) VALUES(:i,:s,:f,:m,'PARTI','TEST','A','F')", i=gone, s=mine["id"], f=fam, m=f"ORG-{RUN}-P")
    for pid in (pupils[0], pupils[1], gone):
        sql("INSERT INTO enrollments(id,school_id,student_id,academic_year_id,class_id) VALUES(:i,:s,:p,:y,:c)", i=uuid.uuid4(), s=mine["id"], p=pid, y=yid, c=cls)
    d = inspector.get("/organisation/evolution").json(); t = d["total"]
    check("trois l'an passé, sept cette année ; un attendu n'est pas revenu", (t["pupils_last"], t["pupils"], t["difference"], t["expected"], t["back"], t["not_back"], t["new"]) == (3, 7, 4, 3, 2, 1, 5), t)
    check("aucun nom d'élève, aucun montant", "PARTI" not in str(d) and "amount" not in str(d))
    check("l'école seule, son papier et celui de l'organisation", inspector.get(f"/organisation/schools/{mine['id']}/evolution").json()["total"]["pupils"] == 7
          and all(inspector.get(p).content[:4] == b"%PDF" for p in ("/organisation/evolution.pdf", f"/organisation/schools/{mine['id']}/evolution.pdf")))
    check("école d'une autre organisation : 404 partout", {inspector.get(f"/organisation/schools/{other['id']}/evolution{x}").status_code for x in ("", ".pdf")} == {404})
    check("résultats fermés à cette coordination : refusés, écran et école", {inspector.get(p).status_code for p in ("/organisation/evolution/results", f"/organisation/schools/{mine['id']}/evolution/results")} == {403})
    check("sans connexion : refusé", CLIENT.get("/api/v1/organisation/evolution").status_code in (401, 403))


def follow_up(promoter: Browser, inspector: Browser, mine: dict) -> None:
    """What the schools still have to finish, and the month on one page: each eye sees its own subjects."""
    print("\n== Suivi des écoles et rapport du mois")
    from pypdf import PdfReader
    r = inspector.get("/organisation/work"); d = r.json()
    check("suivi d'une coordination : les dossiers seulement, personne en danger d'affiché", r.status_code == 200 and d["danger"] is None and {t["code"] for x in d["by_school"] for t in x["tasks"]} <= {"PHONES", "BIRTHS", "LEVELS"} and d["by_school"], d)
    seen = next((x for x in promoter.get("/organisation/work").json()["by_school"] if x["id"] == str(mine["id"])), {"tasks": []})
    home = {x["code"]: x["pupils"]["total"] for x in promoter.get("/organisation/figures").json()["by_school"]}[str(mine["id"])]
    counted = [t["total"] for t in seen["tasks"] if t["code"] == "PHONES"]
    check("les mêmes élèves que sur l'accueil", counted == [home], (counted, home))
    r = promoter.get("/organisation/work")
    check("suivi du promoteur : titulaires et appels en plus, aucun nom d'élève", r.status_code == 200 and "TITULARS" in r.text and "PARTI" not in r.text, r.text[:400])
    pages = {who: PdfReader(io.BytesIO(b.get("/organisation/report.pdf").content)).pages for who, b in (("promoteur", promoter), ("coordination", inspector))}
    check("rapport du mois : une page ; l'argent pour le promoteur, jamais pour la coordination", [len(p) for p in pages.values()] == [1, 1] and "Reçu ce mois" in pages["promoteur"][0].extract_text()
          and "Reçu ce mois" not in pages["coordination"][0].extract_text())
    check("le suivi sur papier", promoter.get("/organisation/work.pdf").content[:4] == b"%PDF")
    check("sans connexion : refusé", {CLIENT.get(f"/api/v1/organisation/{p}").status_code for p in ("work", "work.pdf", "report.pdf")} <= {401, 403})


def money_and_door(promoter: Browser, inspector: Browser, mine: dict, second: dict, other: dict, cashier_id) -> None:
    """Part 3: the money is the school's own, to the franc; the door opens by name for the promoter only."""
    print("\n== Argent et entrée dans une école")
    pupil, desk = mine["pupils"]["PRIMAIRE"], uuid.uuid4()
    enrolled = one("SELECT id FROM enrollments WHERE student_id=:p", p=pupil)[0]
    member = one("SELECT id FROM school_memberships WHERE school_id=:s AND user_id=:u", s=mine["id"], u=cashier_id)[0]
    sql("INSERT INTO finance_cash_sessions(id,school_id,membership_id,business_date) VALUES(:i,:s,:m,CURRENT_DATE)", i=desk, s=mine["id"], m=member)
    charges = {}
    for label, cur, amount, paid, kind, order, due in (("Mois passé", "CDF", 50000, 20000, "MONTHLY", 1, "CURRENT_DATE-45"), ("Mois en cours", "CDF", 50000, 0, "MONTHLY", 2, "CURRENT_DATE"),
                                                       ("Mois à venir", "CDF", 50000, 0, "MONTHLY", 3, "CURRENT_DATE+45"), ("Frais de l’État", "CDF", 10000, 10000, "ONE_OFF", None, "CURRENT_DATE-3"),
                                                       ("Assurance", "USD", 5, 0, "ONE_OFF", None, "CURRENT_DATE-3")):
        charges[label] = uuid.uuid4()
        sql(f"""INSERT INTO finance_charges(id,school_id,enrollment_id,label,currency,net_amount,paid_amount,periodicity,period_label,period_order,due_date)
                VALUES(:i,:s,:e,:l,:c,:a,:p,:k,:l,:o,{due})""", i=charges[label], s=mine["id"], e=enrolled, l=label, c=cur, a=amount, p=paid, k=kind, o=order)
        if paid:
            pay = uuid.uuid4()
            sql("""INSERT INTO finance_payments(id,school_id,enrollment_id,cash_session_id,actor_user_id,amount,currency,receipt_number,idempotency_key)
                   VALUES(:i,:s,:e,:d,:u,:a,:c,:r,:k)""", i=pay, s=mine["id"], e=enrolled, d=desk, u=cashier_id, a=paid, c=cur, r=f"R-{RUN}-{paid}", k=uuid.uuid4().hex)
            sql("INSERT INTO finance_payment_allocations(school_id,payment_id,charge_id,amount) VALUES(:s,:p,:c,:a)", s=mine["id"], p=pay, c=charges[label], a=paid)
    r = promoter.get("/organisation/money")
    d = r.json()
    check("argent de toute l'organisation", r.status_code == 200 and d["schools"] == 2, r.text[:600])
    cdf, usd = ({x["currency"]: x for x in d["total"]["fees"]}.get(c, {}) for c in ("CDF", "USD"))
    check("à payer maintenant : mois passés et frais échus, jamais le mois en cours", [float(cdf[k]) for k in ("due", "due_settled", "late")] == [60000, 30000, 30000] and cdf["rate"] == 50.0, cdf)
    check("les dollars restent à part", float(usd["due"]) == 5 and usd["rate"] == 0.0, usd)
    check("sous le seuil de 60 % : l'école est signalée", d["by_school"][0]["code"] == str(mine["id"]) and d["by_school"][0]["alarming"] is True, d["by_school"])
    check("l'école sans frais est nommée, pas comptée", [(m["id"], m["why"]) for m in d["missing"]] == [(str(second["id"]), "Aucun frais fixé cette année")], d["missing"])
    APP.dependency_overrides[require_school_actor] = lambda: actor_for("PROMOTEUR", mine["id"])
    own = CLIENT.get("/api/v1/finance/recovery/pilotage").json()
    del APP.dependency_overrides[require_school_actor]
    came = {x["currency"]: x for x in d["total"]["received"]}["CDF"]
    check("mêmes montants que l'écran « Pilotage » de l'école", all(float(own["recovery"][c][a]) == float(x[b]) for c, x in (("CDF", cdf), ("USD", usd)) for a, b in (("expected", "expected"), ("regularized", "settled"), ("remaining", "left")))
          and all(float(own["cash"]["CDF"][k]) == float(came[k]) for k in ("today", "week", "month", "year")) and float(came["today"]) == 30000, (own["recovery"], came))
    late = sum(float(x["overdue"] or 0) for x in own["recovery"]["CDF"]["by_fee"] if x["overdue"] not in (None, "None"))
    check("même retard que l'école", late == float(cdf["late"]), late)
    r = promoter.get(f"/organisation/schools/{mine['id']}/money").json()
    check("une école : par classe", len(r["classes"]) == 1 and r["total"]["fees"] == d["total"]["fees"], r)
    check("impression", all(promoter.get(p).content[:4] == b"%PDF" for p in ("/organisation/money.pdf", f"/organisation/schools/{mine['id']}/money.pdf")))
    check("coordination : aucun montant, écran et papier", all(inspector.get("/organisation" + p).status_code == 403 for p in ("/money", "/money.pdf", f"/schools/{other['id']}/money", f"/schools/{other['id']}/money.pdf")))
    room = mine["classes"]["PRIMAIRE"]
    r = promoter.get(f"/organisation/schools/{mine['id']}/classes/{room}/pupils")
    check("une classe par nom", r.status_code == 200 and [x["id"] for x in r.json()["items"]] == [str(pupil)], r.text)
    r = promoter.get(f"/organisation/schools/{mine['id']}/pupils?q=eleve test")
    check("chercher un élève", r.status_code == 200 and len(r.json()["items"]) == 2, r.text)
    guardian = uuid.uuid4()
    sql("INSERT INTO guardians(id,school_id,full_name,phone) VALUES(:i,:s,'Maman Essai','0990000001')", i=guardian, s=mine["id"])
    sql("INSERT INTO family_guardians(school_id,family_id,guardian_id,role,is_primary) VALUES(:s,:f,:g,'MERE',true)", s=mine["id"], f=mine["families"]["PRIMAIRE"], g=guardian)
    r = promoter.get(f"/organisation/schools/{mine['id']}/pupils/{pupil}")
    d = r.json()
    # A fee is late once its calendar month is over (owner, 2026-12-01): the insurance, due three days ago, is late from the 1st to the 3rd.
    over = one("SELECT date_trunc('month',CURRENT_DATE-3)<date_trunc('month',CURRENT_DATE)")[0]
    late, now = (["30000.00", "5.00"], ["50000.00"]) if over else (["30000.00"], ["50000.00", "5.00"])
    check("la fiche : famille, paiements ; pas de pédagogie dans une école qui ne l'a pas", r.status_code == 200 and d["guardians"][0]["phone"] == "0990000001" and len(d["money"]["payments"]) == 2
          and [x["amount"] for x in d["money"]["late"]] == late and [x["amount"] for x in d["money"]["now"]] == now and "results" not in d and "presence" not in d, r.text[:900])
    sql("INSERT INTO saas_entitlements(school_id,module_code,source,status) VALUES(:s,'ACADEMIC','MANUAL','ACTIVE') ON CONFLICT DO NOTHING", s=mine["id"])
    d = promoter.get(f"/organisation/schools/{mine['id']}/pupils/{pupil}").json()
    check("avec la pédagogie : résultats et présences s'ajoutent", "results" in d and d["presence"]["days_called"] == 0, list(d))
    check("l'élève d'une autre école : 404", promoter.get(f"/organisation/schools/{mine['id']}/pupils/{other['pupils']['PRIMAIRE']}").status_code == 404
          and promoter.get(f"/organisation/schools/{other['id']}/pupils/{other['pupils']['PRIMAIRE']}").status_code == 404
          and promoter.get(f"/organisation/schools/{mine['id']}/classes/{other['classes']['PRIMAIRE']}/pupils").json()["items"] == [])
    check("coordination : aucun nom", all(inspector.get(f"/organisation/schools/{other['id']}{p}").status_code == 403 for p in (f"/classes/{other['classes']['PRIMAIRE']}/pupils", "/pupils?q=eleve", f"/pupils/{other['pupils']['PRIMAIRE']}")))
    check("rien ne s'écrit par cet espace", all(promoter.http.request(m, f"/api/v1/organisation/schools/{mine['id']}{p}", json={}, headers={"Authorization": f"Bearer {promoter.token}"}).status_code in (404, 405)
                                              for m in ("POST", "PUT", "PATCH", "DELETE") for p in ("/money", "/pupils", f"/pupils/{pupil}")))


def alerts(promoter: Browser, inspector: Browser, private: str, coord: str, mine: dict) -> None:
    """The daily watch, on the real schools; then the worker rings with its own least-privilege connection."""
    print("\n== Alertes comparatives")
    from datetime import timedelta
    from edusync.adapters import organisation_ringer as R
    from edusync.adapters.postgres_organisation_watch import watch_all
    from edusync.bootstrap.settings import Settings, worker_url
    from edusync.shared.infrastructure.school_time import school_now
    from sqlalchemy import create_engine
    services = APP.state.services
    now = school_now().replace(hour=9)
    now += timedelta(days=1) if now.weekday() == 0 else timedelta(0)                      # not a Monday: no weekly summary here
    sql("UPDATE finance_cash_sessions SET business_date=CURRENT_DATE-3 WHERE school_id=:s", s=mine["id"])
    services.settings.push_provider = "fake"
    check("les notifications du téléphone : acceptées", promoter.http.put("/api/v1/organisation/push", json={"token": "tel-" + "a" * 40}, headers={"Authorization": f"Bearer {promoter.token}"}).status_code == 204
          and inspector.http.put("/api/v1/organisation/push", json={"token": "dead-" + "b" * 40}, headers={"Authorization": f"Bearer {inspector.token}"}).status_code == 204)
    check("le jeton du téléphone n'est pas lisible en base", one("SELECT count(*) FROM organisation_devices WHERE token_ciphertext LIKE '%aaaa%' OR token_hash LIKE '%aaaa%'")[0] == 0)
    check("avant 7 heures : rien", watch_all(services, now.replace(hour=5)) == {})
    first = watch_all(services, now)
    check("le tour du jour est fait pour chaque organisation, une seule fois", {private, coord} <= set(first) and watch_all(services, now) == {}, first)
    d = promoter.get("/organisation/alerts").json()
    kinds = {x["title"] for x in d["open"]}
    check("le promoteur : paiements trop bas et caisse restée ouverte, dans la bonne école", {"Paiements trop bas", "Caisse restée ouverte"} <= kinds and {x["school"]["id"] for x in d["open"]} == {str(mine["id"])}
          and d["unseen"] == len(d["open"]) and d["open"][0]["urgent"] is True and d["checked_at"], d)
    coordination = inspector.get("/organisation/alerts")
    check("la coordination : jamais un mot sur l'argent", coordination.status_code == 200 and "Paiement" not in coordination.text and "aisse" not in coordination.text and str(mine["id"]) not in coordination.text, coordination.text)
    check("rien sur l'argent n'est même écrit pour elle", one("SELECT count(*) FROM organisation_signals WHERE organisation_id=:o AND kind IN ('PAYMENTS','SLOWING','CANCELLED','DESK_OPEN')", o=coord)[0] == 0)
    promoter.http.post("/api/v1/organisation/alerts/seen", headers={"Authorization": f"Bearer {promoter.token}"})
    check("lu : plus rien de nouveau", promoter.get("/organisation/alerts").json()["unseen"] == 0 or now > school_now())
    rung = []

    class Phones:
        async def send_push(self, *, token, title, body, link, data):
            from edusync.shared.messaging.ports import INVALID_TOKEN, SENT, SendResult
            rung.append((token[:4], title, body, link))
            return SendResult(INVALID_TOKEN if token.startswith("dead-") else SENT, provider_message_id="x")
    R.build_push_provider = lambda _: Phones()
    cfg = services.settings
    engine = create_engine(worker_url(Settings()))
    sql("INSERT INTO organisation_rings(organisation_id,user_id,words) SELECT organisation_id,user_id,'Essai' FROM organisation_members WHERE organisation_id=:o", o=coord)
    R.ring_organisations(cfg, engine)
    mine_rung = [r for r in rung if r[0] == "tel-"]
    check("le téléphone du promoteur sonne une fois, sans nom d'école ni montant", len(mine_rung) == 1 and mine_rung[0][1].endswith("urgentes dans vos écoles — Groupe Espoir") and mine_rung[0][3] == "/?page=alertes", rung)
    check("un téléphone mort est oublié", [r[0] for r in sql("SELECT d.revoked_reason FROM organisation_devices d JOIN user_device_sessions s ON s.id=d.session_id WHERE d.revoked_at IS NOT NULL AND s.organisation_id=:o", o=coord)] == ["INVALID_TOKEN"], rung)
    check("rien ne sonne deux fois", R.ring_organisations(cfg, engine) == 0)
    def refused(query: str) -> bool:
        try:
            with engine.begin() as c:
                c.execute(text(query))
        except Exception:  # noqa: BLE001
            return True
        return False
    check("le facteur ne lit ni les alertes, ni les adresses, ni les contacts", all(refused(q) for q in ("SELECT * FROM organisation_signals", "SELECT email FROM users", "SELECT password_hash FROM users",
          "SELECT contact_phone FROM organisations", "SELECT token_hash FROM user_device_sessions")))
    check("une école ne lit rien des alertes", all(refused_in_sql(mine["id"], f"SELECT * FROM {t}") for t in ("organisation_signals", "organisation_measures", "organisation_rings", "organisation_devices", "organisation_signal_reads")))
    sql("UPDATE finance_cash_sessions SET status='CLOSED',closed_at=now() WHERE school_id=:s", s=mine["id"])
    for days in (1, 2, 3):
        watch_all(services, now + timedelta(days=days))
    d = promoter.get("/organisation/alerts").json()
    check("caisse fermée : l'alerte passe dans « réglé » après deux jours calmes", "Caisse restée ouverte" in {x["title"] for x in d["settled"]} and "Caisse restée ouverte" not in {x["title"] for x in d["open"]}, d)
    check("le reste n'est pas répété", one("SELECT count(*) FROM organisation_signals WHERE organisation_id=:o AND kind='PAYMENTS'", o=private)[0] == 1)
    check("ne plus m'avertir ici", promoter.http.delete("/api/v1/organisation/push", headers={"Authorization": f"Bearer {promoter.token}"}).status_code == 204
          and one("SELECT count(*) FROM organisation_devices d JOIN user_device_sessions s ON s.id=d.session_id WHERE d.revoked_at IS NULL AND s.organisation_id=:o", o=private)[0] == 0)
    check("sans connexion : refusé", CLIENT.get("/api/v1/organisation/alerts").status_code in (401, 403))


def main() -> None:
    a, b, c, alone = school("OA"), school("OB"), school("OC"), school("OD")
    prefet, _ = account("prefet"); join(prefet, a["id"], "PREFET_ETUDES")
    teacher, _ = account("prof"); join(teacher, a["id"], "ENSEIGNANT")
    boss, boss_mail = account("promoteur"); join(boss, a["id"], "PROMOTEUR")

    print("\n== Plateforme : droits, code récent, création")
    PLATFORM["actor"] = platform(set())
    check("sans le droit : liste refusée", call("GET").status_code == 403)
    PLATFORM["actor"] = platform({READ})
    check("lecture seule : liste ouverte, création refusée", call("GET").status_code == 200 and call("POST", "", {"name": "X Y", "kind": "PRIVATE"}).status_code == 403)
    PLATFORM["actor"] = platform({READ, MANAGE}, stepped_up=False)
    sql("INSERT INTO user_mfa_factors(user_id,status,secret_ciphertext,confirmed_at) VALUES(:u,'ACTIVE','x',now())", u=PLATFORM["actor"].user_id)
    r = call("POST", "", {"name": "Groupe Espoir", "kind": "PRIVATE"})
    check("sans code récent : le code est demandé", r.status_code == 403 and "MFA_STEP_UP_REQUIRED" in r.text, r.text)
    PLATFORM["actor"] = platform({READ, MANAGE, "platform.schools.create", "platform.schools.read"})
    wanted, key = {"name": "Groupe Espoir", "kind": "PRIVATE", "contact_phone": "0812345678"}, uuid.uuid4().hex
    first, again = call("POST", "", wanted, key=key), call("POST", "", wanted, key=key)
    check("créée une seule fois malgré deux envois", first.status_code == 201 and first.json() == again.json() and again.headers["Idempotent-Replayed"] == "true", again.text)
    private = first.json()["id"]
    check("sans nom ou type inconnu : refusé", call("POST", "", {"name": " ", "kind": "PRIVATE"}).status_code == 422 and call("POST", "", {"name": "Groupe", "kind": "X"}).status_code == 422)
    coord = call("POST", "", {"name": "Coordination Est", "kind": "COORDINATION"}).json()["id"]
    sheet = call("GET", f"/{coord}").json()
    state = {s["code"]: s["state"] for s in sheet["policy"]["subjects"]}
    check("coordination : effectifs et mouvements ouverts, argent interdit", state["HEADCOUNTS"] == state["MOVEMENTS"] == "OPEN" and state["MONEY"] == "FORBIDDEN" and state["PUPIL_NAMES"] == "CLOSED", state)
    r = call("PUT", f"/{coord}/policy", {"subjects": ["MONEY"], "dropout_alert": 10, "payment_alert": 60, "version": 1})
    check("argent demandé pour une coordination : refusé", r.status_code == 422 and "argent" in r.text, r.text)

    print("\n== Écoles : rattacher, prévenir, détacher")
    for sid, org in ((a["id"], private), (b["id"], private), (c["id"], coord)):
        check("école rattachée", call("POST", f"/{org}/schools", {"school_id": str(sid)}).status_code == 200)
    check("déjà dans une autre organisation : refusé", call("POST", f"/{coord}/schools", {"school_id": str(a["id"])}).status_code == 409)
    check("la direction et le promoteur sont prévenus, pas l'enseignant", len(told(prefet)) == 1 and len(told(boss)) == 1 and told(teacher) == [], told(prefet))
    free = {s["id"] for s in call("GET", "/free-schools?q=" + RUN).json()["items"]}
    check("écoles libres : seulement celle qui est seule", str(alone["id"]) in free and not free & {str(a["id"]), str(c["id"])})
    made = CLIENT.post("/api/v1/platform/schools", json={"name": f"École neuve {RUN}", "province": "Haut-Katanga", "organisation_id": coord}, headers={"Idempotency-Key": uuid.uuid4().hex})
    check("école créée directement dans son organisation", made.status_code == 201 and made.json()["id"] in {s["id"] for s in call("GET", f"/{coord}").json()["schools"]}, made.text)
    made = CLIENT.post("/api/v1/platform/schools", json={"name": f"École libre {RUN}", "province": "Haut-Katanga"}, headers={"Idempotency-Key": uuid.uuid4().hex})
    check("école créée seule : aucune organisation", made.status_code == 201 and one("SELECT count(*) FROM organisation_schools WHERE school_id=:s", s=made.json()["id"])[0] == 0)

    print("\n== Personnes et connexion")
    r = call("POST", f"/{private}/members", {"email": boss_mail, "full_name": "Le promoteur", "role": "RESPONSIBLE"})
    check("compte existant : gardé, sans nouveau mot de passe", r.status_code == 201 and r.json()["account"] == "EXISTING" and r.json()["temporary_password"] is None, r.text)
    new_mail, k = f"inspecteur-{RUN.lower()}@example.test", uuid.uuid4().hex
    body = {"email": new_mail, "full_name": "Inspecteur", "role": "OBSERVER"}
    r, replay = call("POST", f"/{coord}/members", body, key=k), call("POST", f"/{coord}/members", body, key=k)
    temporary = r.json()["temporary_password"]
    check("nouveau compte : mot de passe provisoire montré une seule fois", bool(temporary) and replay.json()["temporary_password"] is None)
    check("le mot de passe provisoire n'est gardé nulle part", one("SELECT count(*) FROM idempotency_registry WHERE response_json::text LIKE :p", p=f"%{temporary}%")[0] == 0
          and one("SELECT count(*) FROM audit_events WHERE new_json::text LIKE :p", p=f"%{temporary}%")[0] == 0)
    inspector = Browser(new_mail, temporary)
    r = inspector.sign_in()
    check("première connexion : il faut choisir son mot de passe", r.json().get("password_change_required") is True, r.text)
    inspector.http.post(AUTH + "/password/first-change", json={"change_token": r.json()["change_token"], "new_password": SECRET})
    inspector.password = SECRET
    r = inspector.sign_in()
    check("un seul espace : il s'ouvre directement", r.status_code == 200 and r.json()["scope"] == "ORGANISATION" and r.json()["organisation"]["name"] == "Coordination Est", r.text)
    me = inspector.get("/organisation/me").json()
    check("l'observateur de la coordination voit effectifs et mouvements seulement", me["sees"] == ["HEADCOUNTS", "MOVEMENTS"], me)
    seen = {s["id"] for s in inspector.get("/organisation/schools").json()["items"]}
    check("il voit ses écoles, jamais celles de l'autre organisation", str(c["id"]) in seen and not seen & {str(a["id"]), str(b["id"]), str(alone["id"])})
    check("identifiant d'une autre école dans l'adresse : 404", inspector.get(f"/organisation/schools/{a['id']}").status_code == 404 and inspector.get(f"/organisation/schools/{c['id']}").status_code == 200)
    figures(inspector, c, a)
    del APP.dependency_overrides[require_school_actor], APP.dependency_overrides[require_platform_actor]
    check("sa connexion n'ouvre ni une école ni la plateforme", inspector.get("/settings/overview").status_code == 403 and inspector.get("/platform/schools").status_code == 403
          and inspector.get("/finance/standing/classes").status_code == 403)

    promoter = Browser(boss_mail)
    r = promoter.sign_in()
    spaces = {(x["scope"], x.get("organisation_code")) for x in r.json().get("contexts", [])}
    code = next((x[1] for x in spaces if x[0] == "ORGANISATION"), None)
    check("promoteur d'une école et responsable : il choisit son espace", r.json().get("choice_required") is True and {x[0] for x in spaces} == {"SCHOOL", "ORGANISATION"}, r.text)
    r = promoter.sign_in(scope="ORGANISATION", organisation_code=code)
    check("espace de l'organisation ouvert", r.status_code == 200 and "MONEY" in promoter.get("/organisation/me").json()["sees"], r.text)
    money_and_door(promoter, inspector, a, b, c, boss)
    alerts(promoter, inspector, private, coord, a)
    follow_up(promoter, inspector, a)
    other = one("SELECT code FROM organisations WHERE id=:i", i=coord)[0]
    check("le code d'une autre organisation ne s'ouvre pas", Browser(boss_mail).sign_in(scope="ORGANISATION", organisation_code=other).status_code == 403
          and promoter.post("/switch", {"scope": "ORGANISATION", "organisation_code": other}).status_code == 403)
    r = promoter.post("/refresh")
    check("renouvellement : reste dans l'organisation, jamais la plateforme", r.status_code == 200 and r.json()["scope"] == "ORGANISATION" and r.json()["organisation"]["code"] == code, r.text)
    ctx = promoter.http.get(AUTH + "/contexts").json()
    check("« Changer d'espace » montre les deux et l'espace actuel", ctx["current"]["organisation_code"] == code and ctx["current_valid"] and [i["roles"] for i in ctx["contexts"] if i["scope"] == "ORGANISATION"] == [["Responsable de l’organisation"]], ctx)
    old = promoter.token
    school_code = next(i["school_code"] for i in ctx["contexts"] if i["scope"] == "SCHOOL")
    r = promoter.post("/switch", {"scope": "SCHOOL", "school_code": school_code})
    check("il passe dans son école sans mot de passe", r.status_code == 200 and r.json()["scope"] == "SCHOOL" and promoter.get("/settings/overview").status_code == 200, r.text)
    check("l'ancien accès de l'organisation est fermé", promoter.http.get("/api/v1/organisation/me", headers={"Authorization": f"Bearer {old}"}).status_code == 401)
    check("dans l'école, l'espace de l'organisation reste fermé", promoter.get("/organisation/me").status_code == 403)
    own = promoter.get("/settings/organisation").json()
    check("l'école lit qui la suit et ce qui est vu", own["attached"] and own["name"] == "Groupe Espoir" and len(own["subjects"]) == 8, own)
    check("et revient à l'organisation", promoter.post("/switch", {"scope": "ORGANISATION", "organisation_code": code}).json().get("scope") == "ORGANISATION")
    r = promoter.http.post(AUTH + "/organisation/password", headers={"Authorization": f"Bearer {promoter.token}"}, json={"current_password": "faux", "new_password": SECRET + "x"})
    check("changer son mot de passe demande l'ancien", r.status_code == 400, r.text)

    print("\n== Base de données : ce que l'école peut lire")
    check("l'école lit son rattachement, pas celui des autres", len(as_school(a["id"], "SELECT school_id FROM organisation_schools")) == 1 and as_school(alone["id"], "SELECT school_id FROM organisation_schools") == []
          and [r[0] for r in as_school(a["id"], "SELECT name FROM organisations")] == ["Groupe Espoir"] and as_school(alone["id"], "SELECT name FROM organisations") == [])
    check("l'école ne lit pas les membres ni les contacts", refused_in_sql(a["id"], "SELECT * FROM organisation_members") and refused_in_sql(a["id"], "SELECT contact_phone FROM organisations"))
    check("l'école ne change rien", all(refused_in_sql(a["id"], q) for q in ("UPDATE organisation_schools SET detached_at=now()", "UPDATE organisation_policies SET subjects='{}'", "DELETE FROM organisations")))

    print("\n== Changements qui comptent tout de suite")
    APP.dependency_overrides[require_platform_actor] = lambda: PLATFORM["actor"]
    r = call("PUT", f"/{private}/policy", {"subjects": ["MOVEMENTS"], "dropout_alert": 5, "payment_alert": 70, "version": 1})
    check("réglage changé : vu à la demande suivante", r.status_code == 200 and promoter.get("/organisation/me").json()["sees"] == ["HEADCOUNTS", "MOVEMENTS"], r.text)
    check("l'école est prévenue du changement", len(told(prefet)) == 2)
    check("deux personnes en même temps : la seconde recharge", call("PUT", f"/{private}/policy", {"subjects": [], "dropout_alert": 5, "payment_alert": 70, "version": 1}).status_code == 409)
    pupils = one("SELECT count(*) FROM students WHERE school_id=:s", s=b["id"])[0]
    check("détacher demande un motif", call("POST", f"/{private}/schools/{b['id']}/detach", {"reason": ""}).status_code == 422)
    r = call("POST", f"/{private}/schools/{b['id']}/detach", {"reason": "École vendue"})
    seen = {s["id"] for s in promoter.get("/organisation/schools").json()["items"]}
    check("école détachée : plus visible, toutes ses données restent", r.status_code == 200 and seen == {str(a["id"])} and promoter.get(f"/organisation/schools/{b['id']}").status_code == 404
          and one("SELECT count(*) FROM students WHERE school_id=:s", s=b["id"])[0] == pupils, r.text)
    check("elle peut rejoindre une autre organisation", call("POST", f"/{coord}/schools", {"school_id": str(b["id"])}).status_code == 200)

    call("POST", f"/{coord}/suspend", {"reason": "Contrat terminé"})
    r = inspector.get("/organisation/me")
    check("organisation suspendue : l'espace se ferme aussitôt", r.status_code == 403 and r.headers.get("X-EduSync-Space") == "WITHDRAWN" and inspector.post("/refresh").status_code == 401 and inspector.sign_in().status_code == 403)
    check("ses écoles continuent de travailler", one("SELECT status FROM schools WHERE id=:s", s=c["id"])[0] == "ACTIVE")
    call("POST", f"/{coord}/reopen", {"reason": "Contrat repris"})
    check("remise en service : la connexion revient", inspector.sign_in().status_code == 200)
    r = call("POST", f"/{private}/members/{boss}/withdraw", {"reason": "Fin de mandat"})
    check("membre retiré : accès coupé", r.status_code == 200 and promoter.get("/organisation/me").status_code == 403 and promoter.post("/refresh").status_code == 401, r.text)
    r = promoter.sign_in()
    check("il garde son école", r.status_code == 200 and r.json()["scope"] == "SCHOOL", r.text)

    print("\n== Second facteur")
    from edusync.adapters.postgres_platform_mfa import TotpAuthenticator
    uid = one("SELECT id FROM users WHERE email=:e", e=new_mail)[0]
    from edusync.shared.infrastructure import mfa
    sealed, shown = TotpAuthenticator(APP.state.services.settings).new_secret(uid, new_mail)
    sql("INSERT INTO user_mfa_factors(user_id,status,secret_ciphertext,confirmed_at,last_used_step) VALUES(:u,'ACTIVE',:c,now(),0)", u=uid, c=sealed)
    r = inspector.sign_in()
    check("compte avec code de vérification : demandé avant d'entrer", r.json().get("mfa_required") is True and r.json()["scope"] == "ORGANISATION" and inspector.token is None, r.text)
    r = inspector.post("/mfa/verify", {"mfa_token": r.json()["mfa_token"], "code": code_now(mfa, shown["secret"])})
    check("avec le bon code : l'organisation s'ouvre", r.status_code == 200 and r.json()["scope"] == "ORGANISATION" and inspector.get("/organisation/me").status_code == 200, r.text)

    actions = {r[0] for r in sql("SELECT DISTINCT action FROM audit_events WHERE entity_type='Organisation'")}
    check("tout est tracé", {"ORGANISATION_CREATED", "ORGANISATION_POLICY_CHANGED", "ORGANISATION_SCHOOL_ATTACHED", "ORGANISATION_SCHOOL_DETACHED", "ORGANISATION_MEMBER_ADDED",
                             "ORGANISATION_MEMBER_WITHDRAWN", "ORGANISATION_SUSPENDED", "ORGANISATION_REOPENED"} <= actions, actions)


def code_now(mfa, secret: str) -> str:
    import base64, hashlib, hmac, struct, time  # noqa: E401
    pad = secret + "=" * (-len(secret) % 8)
    digest = hmac.new(base64.b32decode(pad), struct.pack(">Q", int(time.time()) // mfa.STEP_SECONDS), hashlib.sha1).digest()
    at = digest[-1] & 15
    return str((struct.unpack(">I", digest[at:at + 4])[0] & 0x7FFFFFFF) % 10 ** mfa.DIGITS).zfill(mfa.DIGITS)


if __name__ == "__main__":
    main()
    failed = [n for s, n in RESULTS if s == "FAIL"]
    print(f"\nTOTAL {len(RESULTS)} PASS {len(RESULTS) - len(failed)} FAIL {len(failed)}")
    sys.exit(1 if failed else 0)
