"""Portail parents, étape 1 : le compte du parent — real HTTP + real PostgreSQL (owner, 2026-12-25).

    python tools/local/isolated_db.py env <db> -- ../.venv/Scripts/python.exe ../tools/ci/parent_portal_postgres_integration.py

The parent's own sign-in is the real one (tokens, cookie, sessions); only the staff actors are replaced, as in the other scripts.
"""
from __future__ import annotations

import base64
import random
import sys
import uuid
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


if __name__ == "__main__":
    A, B = school("PA"), school("PB")
    run(A, B)
    bad = [n for s, n in H.RESULTS if s == "FAIL"]
    print(f"\n{len(H.RESULTS) - len(bad)}/{len(H.RESULTS)} contrôles réussis")
    sys.exit(1 if bad else 0)
