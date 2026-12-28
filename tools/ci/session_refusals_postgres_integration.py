"""Why a renewal is refused — real HTTP + real PostgreSQL (owner, 2026-12-28: « EduSync doit toujours s'ouvrir »).

A member of a school signs in; each time one thing changes, POST /auth/refresh and GET /auth/contexts must answer 401 with the
right cause, and a refusal must never end a valid session. CI=true, localhost only. Exits 1 on any FAIL.

    python tools/local/isolated_db.py env <db> -- ../.venv/Scripts/python.exe ../tools/ci/session_refusals_postgres_integration.py
"""
from __future__ import annotations

import os
import secrets
import sys
from pathlib import Path

os.environ.setdefault("EDUSYNC_EMAIL_PROVIDER", "fake"); os.environ.setdefault("EDUSYNC_PUSH_PROVIDER", "fake")
sys.path.insert(0, str(Path(__file__).resolve().parent))
import three_roles_postgres_integration as H  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from three_roles_postgres_integration import actor_for, check, one, school, sql  # noqa: E402

from edusync.shared.infrastructure.security import hash_password  # noqa: E402

H.CLIENT.__enter__()
API = "/api/v1/auth"
PASSWORD = secrets.token_urlsafe(18)
S = school("L")
UID = actor_for("CAISSIER", S["id"]).user_id
EMAIL = one("SELECT email FROM users WHERE id=:u", u=UID)[0]
CODE = one("SELECT code FROM schools WHERE id=:s", s=S["id"])[0]
sql("UPDATE users SET password_hash=:p, must_change_password=false WHERE id=:u", p=hash_password(PASSWORD), u=UID)


def device() -> TestClient:
    c = TestClient(H.CLIENT.app)
    r = c.post(f"{API}/login", json={"email": EMAIL, "password": PASSWORD, "scope": "SCHOOL", "school_code": CODE})
    assert r.status_code == 200 and "access_token" in r.json(), f"{r.status_code} {r.text[:300]}"
    return c


def renewed(c: TestClient, label: str) -> None:
    r = c.post(f"{API}/refresh")
    check(f"{label} : renouvelé", r.status_code == 200 and r.json()["scope"] == "SCHOOL", f"{r.status_code} {r.text[:200]}")


def refused(c: TestClient, label: str, code: str, *, confirmed: bool = True, contexts: bool = True) -> None:
    for method, path in (("POST", "/refresh"), ("GET", "/contexts"))[: 2 if contexts else 1]:
        r = c.request(method, API + path); d = r.json().get("detail")
        check(f"{label} : {path} dit {code}", r.status_code == 401 and isinstance(d, dict) and (d["code"], d["confirmed"]) == (code, confirmed), f"{r.status_code} {r.text[:200]}")


def undo(statement: str, **p) -> None:
    sql(statement, **p)


print("\n== Une raison par refus")
refused(TestClient(H.CLIENT.app), "sans cookie", "COOKIE_MISSING", confirmed=False)
stranger = device(); name = next(iter(stranger.cookies.jar)).name
stranger.cookies.clear(); stranger.cookies.set(name, secrets.token_urlsafe(32), path="/api/v1/auth")
refused(stranger, "cookie inconnu", "SESSION_NOT_FOUND", confirmed=False)

c = device(); renewed(c, "session valide"); renewed(c, "deux renouvellements")
sql("UPDATE schools SET status='SUSPENDED' WHERE id=:s", s=S["id"])
refused(c, "école suspendue", "SCHOOL_SUSPENDED", contexts=False)
undo("UPDATE schools SET status='ACTIVE' WHERE id=:s", s=S["id"])
renewed(c, "l'école rouvre, le refus n'a rien fermé")

sql("UPDATE users SET active=false WHERE id=:u", u=UID)
refused(c, "compte désactivé", "ACCOUNT_DISABLED")
undo("UPDATE users SET active=true WHERE id=:u", u=UID)
renewed(c, "le compte est réactivé, le refus n'a rien fermé")

sql("UPDATE school_memberships SET active=false WHERE user_id=:u AND school_id=:s", u=UID, s=S["id"])
refused(c, "appartenance retirée", "ACCESS_CHANGED", contexts=False)
undo("UPDATE school_memberships SET active=true WHERE user_id=:u AND school_id=:s", u=UID, s=S["id"])
renewed(c, "l'appartenance revient, le refus n'a rien fermé")

sql("UPDATE user_device_sessions SET mfa_required=true, mfa_verified_at=NULL WHERE user_id=:u AND revoked_at IS NULL", u=UID)
refused(c, "code de sécurité exigé", "MFA_REQUIRED", contexts=False)
undo("UPDATE user_device_sessions SET mfa_required=false WHERE user_id=:u AND revoked_at IS NULL", u=UID)
renewed(c, "le code n'est plus exigé, le refus n'a rien fermé")

print("\n== Sessions fermées : la raison écrite au moment de la fermeture")
for reason, code, confirmed in (("PASSWORD_CHANGED", "PASSWORD_CHANGED", True), ("PASSWORD_RESET", "PASSWORD_CHANGED", True), ("USER_REVOKED", "SESSION_REVOKED", True),
                                ("MEMBER_DEACTIVATED", "ACCESS_CHANGED", True), ("REPLACED_IN_BROWSER", "SESSION_NOT_FOUND", False)):
    d = device()
    sql("UPDATE user_device_sessions SET revoked_at=now(), revoked_reason=:r WHERE id=(SELECT id FROM user_device_sessions WHERE user_id=:u ORDER BY created_at DESC LIMIT 1)", r=reason, u=UID)
    refused(d, reason, code, confirmed=confirmed)
renewed(c, "les autres appareils de la personne restent ouverts")

old = device()
sql("UPDATE user_device_sessions SET expires_at=now()-interval '1 minute' WHERE id=(SELECT id FROM user_device_sessions WHERE user_id=:u ORDER BY created_at DESC LIMIT 1)", u=UID)
refused(old, "trop ancienne", "SESSION_NOT_FOUND", confirmed=False, contexts=False)

print("\n== Déconnexion et mot de passe, par les vrais écrans")
e = device(); saved = e.cookies.get(name, path="/api/v1/auth"); e.post(f"{API}/logout")
e.cookies.clear(); e.cookies.set(name, saved, path="/api/v1/auth")
refused(e, "déconnexion demandée", "SESSION_REVOKED")
renewed(c, "se déconnecter d'un appareil ne ferme pas l'autre")

H.CLIENT.__exit__(None, None, None)
fails = [r for r in H.RESULTS if r[0] == "FAIL"]
print(f"\n{len(H.RESULTS) - len(fails)}/{len(H.RESULTS)} PASS · {len(fails)} FAIL")
sys.exit(1 if fails else 0)
