"""Platform console, second factor, team, announcements, data imports and role policies — real HTTP + real PostgreSQL.

No other integration reached these screens (26/12/2026, when their rules moved to `domain`). The platform account signs in
for real: password, enrolment of the second factor, step-up. Checks:
1. first installation, sign-in, second factor, recovery code, account links (used once);
2. schools: creation, search, sheet, edit with version, export, suspension, administrator bootstrap;
3. team: roles, members, individual rights, last Manager, replay, resets; accounts directory, dashboard;
4. announcements: preview, confirmed figure, replay, inbox, devices; alert recipients;
5. imports of pupils, staff and past payments: stale batch, warnings, replay, cancellation, reports;
6. role policies of a school: adjustment, approval, separation of duties, conversion of a cloned role.

    python tools/local/isolated_db.py env <db> -- ../.venv/Scripts/python.exe ../tools/ci/platform_console_imports_postgres_integration.py

EDUSYNC_TRANSCRIPT=<file> also writes every answer (identifiers, dates and secrets masked), to compare two versions of the code.
CI=true, localhost only (three_roles_postgres_integration). Exits 1 on any FAIL.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
import sys
import uuid
from functools import lru_cache
from io import BytesIO
from pathlib import Path

os.environ.setdefault("EDUSYNC_EMAIL_PROVIDER", "fake"); os.environ.setdefault("EDUSYNC_PUSH_PROVIDER", "fake")
sys.path.insert(0, str(Path(__file__).resolve().parent))
import three_roles_postgres_integration as H  # noqa: E402
from openpyxl import load_workbook  # noqa: E402
from three_roles_postgres_integration import CLIENT, RUN, actor_for, as_, check, key, one, school, sql  # noqa: E402

from edusync.modules.migration_import.import_contract import build_template  # noqa: E402
from edusync.shared.infrastructure.mfa import current_step, totp_code  # noqa: E402
from edusync.shared.infrastructure.security import hash_password  # noqa: E402

API = "/api/v1"
LINES: list[str] = []
SEEN: dict[str, str] = {}
SECRET_KEYS = {"temporary_password", "secret", "manual_key", "otpauth_uri", "otpauth_url", "qr_svg", "qr", "recovery_codes", "access_token", "mfa_token", "change_token", "code", "next_cursor", "trace_id", "correlation_id"}


def mask(x):
    if isinstance(x, dict):
        return {k: ("***" if k in SECRET_KEYS and v and k != "code" else mask(v)) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [mask(v) for v in x]
    if isinstance(x, (int, bool, float)) or x is None:
        return x
    s = str(x).replace(RUN.lower(), "<run>").replace(RUN, "<RUN>")
    s = re.sub(r"\d{4}-\d\d-\d\dT[\d:.]+(\+00:00|Z)?", "<time>", s)
    s = re.sub(r"\d{4}-\d\d-\d\d \d\d:\d\d:\d\d[.\d]*(\+\d\d(:?\d\d)?)?", "<time>", s)
    s = re.sub(r"\d\d/\d\d/\d{4} (à )?\d\d:\d\d", "<time>", s)
    s = re.sub(r"EDS-\d{6}", "EDS-<n>", s)
    s = re.sub(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", lambda m: SEEN.setdefault(m[0], f"#{len(SEEN)}"), s)
    return re.sub(r"\b[0-9a-f]{8}\b", "<hex>", s)


def note(label, status, body):
    LINES.append(json.dumps([mask(label), status, mask(body)], ensure_ascii=False, sort_keys=True, default=str))


class Platform:
    """A platform account signed in for real: every call carries its own access token."""
    def __init__(self, email, password):
        self.email, self.password, self.token, self.step = email, password, None, None

    def call(self, method, path, body=None, *, k=None, status=None):
        r = CLIENT.request(method, API + path, json=body, headers={"Idempotency-Key": k or uuid.uuid4().hex, **({"Authorization": f"Bearer {self.token}"} if self.token else {})})
        try:
            out = r.json()
        except ValueError:
            out = r.text
        note(f"{method} {path}", r.status_code, out)
        if status is not None:
            check(f"{method} {path.split('?')[0]} → {status}", r.status_code == status, f"{r.status_code} {r.text[:300]}")
        return out

    def next_code(self):
        self.step = max(current_step() - 1, (self.step or 0) + 1)
        return totp_code(self.secret, self.step)

    def enter(self):
        out = self.call("POST", "/auth/login", {"email": self.email, "password": self.password, "scope": "PLATFORM"}, status=200)
        if out.get("mfa_enrollment_required"):
            started = self.call("POST", "/auth/mfa/enroll/start", {"mfa_token": out["mfa_token"]}, status=200)
            self.secret = started["secret"]
            self.call("POST", "/auth/mfa/enroll/confirm", {"mfa_token": out["mfa_token"], "code": "000000"}, status=400)
            out = self.call("POST", "/auth/mfa/enroll/confirm", {"mfa_token": out["mfa_token"], "code": self.next_code()}, status=200)
            self.recovery = out["recovery_codes"]
        else:
            out = self.call("POST", "/auth/mfa/verify", {"mfa_token": out["mfa_token"], "recovery_code": self.recovery.pop()}, status=200)
        self.token = out["access_token"]
        return self

    def confirm(self):
        """The recent code asked by sensitive actions."""
        sql("UPDATE user_device_sessions SET mfa_stepup_at=now() WHERE user_id=(SELECT id FROM users WHERE email=:e) AND revoked_at IS NULL", e=self.email)


def member(role: str) -> Platform:
    email, password = f"{role.lower()}-{RUN.lower()}@example.test", secrets.token_urlsafe(18)
    uid = one("""INSERT INTO users(email,full_name,password_hash,active,is_platform_admin,must_change_password,password_set_by)
                 VALUES(:e,:n,:p,true,true,false,'PLATFORM') RETURNING id""", e=email, n=f"Personne {role} {RUN}", p=hash_password(password))[0]
    aid = one("INSERT INTO rbac_assignments(user_id,role_id,reason) SELECT :u,id,'Essai CI' FROM rbac_roles WHERE code=:c AND level='PLATFORM' AND school_id IS NULL RETURNING id", u=uid, c=role)[0]
    sql("INSERT INTO rbac_assignment_scopes(assignment_id,scope_type,scope_value) VALUES(:i,'PLATFORM',NULL)", i=aid)
    sql("INSERT INTO platform_account_status(user_id,status,reason) VALUES(:u,'ACTIVE','CI') ON CONFLICT (user_id) DO NOTHING", u=uid)
    p = Platform(email, password); p.id = str(uid)
    return p


def link_for(user_id, purpose) -> str:
    """A known secret on the open link of an account (the real one only leaves by e-mail)."""
    known = secrets.token_urlsafe(32)
    sql("UPDATE account_tokens SET token_hash=:h WHERE user_id=:u AND purpose=:p AND used_at IS NULL AND revoked_at IS NULL",
        h=hashlib.sha256(known.encode()).hexdigest(), u=user_id, p=purpose)
    return known


# ---------------------------------------------------------------------------------------------------------- 1. entering
def entering() -> Platform:
    print("\n== Première installation, connexion, deuxième étape, liens par e-mail")
    guest = Platform("x", "x")
    st = guest.call("GET", "/setup/status", status=200)
    first = {"full_name": "Premier Manager", "email": f"premier-{RUN.lower()}@example.test", "password": "Un-mot-de-passe-long-1"}
    if st["setup_required"]:
        guest.call("POST", "/setup/first-manager", first, status=201)
    guest.call("POST", "/setup/first-manager", {**first, "email": "autre@example.test"}, status=409)
    guest.call("GET", "/setup/status", status=200)
    boss = member("MANAGER_SYSTEME").enter()
    guest.call("POST", "/auth/login", {"email": boss.email, "password": "faux", "scope": "PLATFORM"}, status=401)
    boss.call("GET", "/auth/platform/mfa", status=200)
    boss.call("POST", "/auth/platform/mfa/step-up", {"code": "000000"}, status=400)
    code = boss.next_code()
    boss.call("POST", "/auth/platform/mfa/step-up", {"code": code}, status=200)
    boss.call("POST", "/auth/platform/mfa/step-up", {"code": code}, status=400)
    old = boss.token; used = boss.recovery[-1]; boss.enter()
    again = guest.call("POST", "/auth/login", {"email": boss.email, "password": boss.password, "scope": "PLATFORM"}, status=200)
    guest.call("POST", "/auth/mfa/verify", {"mfa_token": again["mfa_token"], "recovery_code": used}, status=400)
    check("la connexion rend un nouveau jeton", old != boss.token)
    guest.call("POST", "/auth/password/forgot", {"email": boss.email}, status=202)          # a platform account: a Manager resets it
    check("aucun lien pour un compte de la plateforme", one("SELECT count(*) FROM account_tokens WHERE user_id=:u", u=boss.id)[0] == 0)
    letters = [r[0] for r in sql("SELECT m.subject FROM communication_messages m JOIN communication_recipients r ON r.message_id=m.id WHERE r.user_id=:u", u=boss.id)]
    check("mais un mail lui dit qui peut l'aider", letters == ["Mot de passe oublié : votre Manager Système vous aide"], letters)
    clerk = actor_for("CAISSIER", school("L")["id"]).user_id; address = one("SELECT email FROM users WHERE id=:u", u=clerk)[0]
    guest.call("POST", "/auth/password/forgot", {"email": address}, status=202)
    guest.call("POST", "/auth/password/forgot", {"email": "inconnu@example.test"}, status=202)
    link = link_for(clerk, "PASSWORD_RESET")
    guest.call("POST", "/auth/password/reset", {"token": link, "new_password": "Nouveau-mot-de-passe-2"}, status=200)
    guest.call("POST", "/auth/password/reset", {"token": link, "new_password": "Nouveau-mot-de-passe-2"}, status=400)
    return boss


# ---------------------------------------------------------------------------------------------------------- 2. schools
def schools(boss: Platform) -> str:
    print("\n== Écoles")
    body = {"name": f"Lycée Test {RUN}", "province": "kinshasa", "city": "Kinshasa", "phone": "0812345678", "contact_name": "Promoteur Test", "contact_phone": "+243 81 000 00 01"}
    boss.confirm()
    made = boss.call("POST", "/platform/schools", body, status=201); sid = made["id"]
    for bad in ({"province": "Katanga"}, {"phone": "12"}, {"name": " x "}, {"email": "x"}):
        boss.call("POST", "/platform/schools", {**body, **bad}, status=422)
    for q in ("", f"?q={RUN}", f"?q=lycee%20{RUN}&sort=recent", "?status=X", "?config=ADMIN_MISSING&limit=1", "?sort=X", "?cursor=faux", f"?needs_admin=true&q={RUN}"):
        out = boss.call("GET", "/platform/schools-page" + (q or f"?q={RUN}"))
        if q == "?config=ADMIN_MISSING&limit=1":
            LINES.pop(); check("une page puis la suivante", bool(out["items"]))
            if out.get("next_cursor"):
                nxt = boss.call("GET", f"/platform/schools-page{q}&cursor={out['next_cursor']}"); LINES.pop()
                check("la page suivante ne répète rien", nxt["items"] and nxt["items"][0]["id"] != out["items"][0]["id"], nxt)
    boss.call("GET", "/platform/schools/city-suggestions?province=Kinshasa", status=200)
    LINES.pop()
    boss.call("GET", f"/platform/schools/export.csv?q={RUN}", status=200)
    sheet = boss.call("GET", f"/platform/schools/{sid}/detail", status=200)
    boss.call("GET", f"/platform/schools/{uuid.UUID(int=1)}/detail", status=404)
    edit = {**body, "city": "Maluku", "version": sheet["school"]["version"], "reason": "Adresse corrigée"}
    boss.call("PATCH", f"/platform/schools/{sid}", edit, status=200)
    boss.call("PATCH", f"/platform/schools/{sid}", edit, status=409)
    boss.confirm()
    admin = {"email": f"admin-{RUN.lower()}@example.test", "full_name": "Admin École"}
    out = boss.call("POST", f"/platform/schools/{sid}/bootstrap-admin", admin)
    check("premier administrateur créé, mot de passe montré une fois", bool(out.get("temporary_password")), out)
    boss.call("POST", f"/platform/schools/{sid}/bootstrap-admin", admin)
    boss.call("POST", f"/platform/schools/{sid}/bootstrap-admin", {**admin, "email": f"invite-{RUN.lower()}@example.test", "delivery": "INVITATION"})
    sheet = boss.call("GET", f"/platform/schools/{sid}/detail", status=200)
    for a in sheet.get("administrators", [])[:1]:
        boss.call("POST", f"/platform/schools/{sid}/admins/{a['membership_id']}/reset-access", {"reason": "Mot de passe perdu"})
    guest = Platform("x", "x")
    uid = one("SELECT id FROM users WHERE email=:e", e=f"invite-{RUN.lower()}@example.test")
    if uid:
        link = link_for(uid[0], "INVITATION")
        guest.call("GET", f"/auth/invitations/{link}", status=200); LINES[-1] = LINES[-1].replace(link, "***")
        guest.call("POST", "/auth/invitations/inspect", {"token": link}, status=200)
        guest.call("POST", "/auth/invitations/accept", {"token": link, "new_password": "Mon-mot-de-passe-3"}, status=200)
        guest.call("POST", "/auth/invitations/accept", {"token": link, "new_password": "Mon-mot-de-passe-3"}, status=400)
    boss.call("POST", f"/platform/schools/{sid}/suspend", {"reason": "Essai de suspension"}, status=200)
    boss.call("GET", f"/platform/schools-page?q={RUN}&status=SUSPENDED", status=200)
    boss.call("POST", f"/platform/schools/{sid}/reactivate", status=200)
    boss.call("GET", f"/platform/schools/{sid}/detail", status=200)
    return sid


# ---------------------------------------------------------------------------------------------------------- 3. team
def team(boss: Platform) -> None:
    print("\n== Équipe plateforme, comptes, tableau de bord")
    T, R = "/platform/team", {"reason": "Motif de l’essai CI"}
    boss.confirm()
    for p in ("/me", "/capabilities", "/roles", f"/users?q={RUN}", "/users?status=X", f"/candidates?q={RUN}"):
        boss.call("GET", T + p)
    caps = [c["code"] for c in boss.call("GET", T + "/capabilities")["items"] if not c.get("reserved")] if isinstance(boss.call("GET", T + "/capabilities"), dict) else []
    pick = [c for c in ("platform.schools.read", "platform.audit.read") if c in caps] or ["platform.schools.read"]
    role = {"code": f"AIDE_{RUN}", "label": "Aide", "description": "", "capabilities": pick[:1]}
    made = boss.call("POST", T + "/roles", role, status=201); rid = made["id"]
    boss.call("POST", T + "/roles", role, status=409)
    boss.call("POST", T + "/roles", {**role, "code": f"X_{RUN}", "capabilities": ["inconnu.x"]}, status=422)
    boss.call("PUT", f"{T}/roles/{rid}", {"label": "Aide 2", "description": "d", "capabilities": pick, "version": made.get("version", 1)}, status=200)
    boss.call("PUT", f"{T}/roles/{rid}", {"label": "Aide 3", "description": "d", "capabilities": pick, "version": 99}, status=409)
    boss.call("POST", f"{T}/roles/{rid}/activate", R, status=200)
    boss.call("POST", f"{T}/roles/{rid}/clone", {"code": f"COPIE_{RUN}", "label": "Copie"}, status=201)
    new = {"email": f"aide-{RUN.lower()}@example.test", "full_name": f"Aide {RUN}", "role_codes": [role["code"]], **R}
    k = uuid.uuid4().hex
    u = boss.call("POST", T + "/users", {**new, "delivery": "TEMPORARY"}, k=k, status=201)["id"]
    again = boss.call("POST", T + "/users", {**new, "delivery": "TEMPORARY"}, k=k)
    check("double clic : la première réponse, sans le mot de passe", again.get("id") == u and not again.get("temporary_password"), again)
    boss.call("POST", T + "/users", {**new, "delivery": "TEMPORARY"}, status=409)
    v = boss.call("POST", T + "/users", {**new, "email": f"lien-{RUN.lower()}@example.test"}, status=201)["id"]
    boss.call("POST", f"{T}/users/{v}/invitation/resend", R, status=200)
    boss.call("GET", f"{T}/users/{v}", status=200)
    extra = "platform.health.read"
    boss.call("POST", f"{T}/users/{u}/capabilities", {"capability_code": extra, **R}, status=201)
    boss.call("POST", f"{T}/users/{u}/capabilities", {"capability_code": extra, **R}, status=409)
    boss.call("POST", f"{T}/users/{u}/capabilities", {"capability_code": extra, "valid_until": "2020-01-01T00:00:00Z", **R}, status=422)
    boss.call("GET", f"{T}/users/{u}", status=200)
    boss.call("POST", f"{T}/users/{u}/capabilities/{extra}/revoke", R, status=200)
    boss.call("POST", f"{T}/users/{u}/capabilities", {"capability_code": extra, "valid_until": "2999-01-01T00:00:00Z", **R}, status=201)
    sql("UPDATE platform_capability_grants SET valid_until=now()-interval '1 minute', valid_from=now()-interval '1 hour' WHERE user_id=:u AND active", u=u)
    boss.call("GET", f"{T}/users/{u}", status=200)
    boss.call("POST", f"{T}/users/{u}/roles", {"role_code": "MANAGER_SYSTEME", **R}, status=200)
    boss.call("GET", T + "/me", status=200)
    boss.call("POST", f"{T}/users/{u}/roles/MANAGER_SYSTEME/revoke", R, status=200)
    boss.call("POST", f"{T}/users/{u}/roles/MANAGER_SYSTEME/revoke", R)
    boss.call("POST", f"{T}/users/{u}/suspend", R, status=200)
    boss.call("GET", f"{T}/users?q={RUN}&status=SUSPENDED", status=200)
    boss.call("POST", f"{T}/users/{u}/reactivate", R, status=200)
    out = boss.call("POST", f"{T}/users/{u}/password-reset", R, status=200)
    check("mot de passe provisoire rendu une fois", bool(out.get("temporary_password")), out)
    boss.call("POST", f"{T}/users/{v}/password-link", R, status=409)                       # never entered: the invitation, not a password
    guest = Platform("x", "x")
    guest.call("POST", "/auth/invitations/accept", {"token": link_for(v, "INVITATION"), "new_password": "Premier-mot-de-passe-1"}, status=200)
    boss.call("POST", f"{T}/users/{v}/invitation/resend", R, status=409)
    boss.call("POST", f"{T}/users/{v}/password-link", R, status=200)
    lost, sign_in = f"lien-{RUN.lower()}@example.test", "Deuxieme-mot-de-passe-2"
    for _ in range(7):
        guest.call("POST", "/auth/login", {"email": lost, "password": "faux", "scope": "PLATFORM"}); LINES.pop()
    guest.call("POST", "/auth/password/reset", {"token": link_for(v, "PASSWORD_RESET"), "new_password": sign_in}, status=200)
    out = guest.call("POST", "/auth/login", {"email": lost, "password": sign_in, "scope": "PLATFORM"}, status=200)
    check("le nouveau mot de passe ouvre, et le code à 6 chiffres reste demandé", out.get("mfa_enrollment_required") is True and "access_token" not in out, out)
    boss.call("POST", f"{T}/users/{u}/mfa-reset", {**R, "reset_password": True}, status=200)
    boss.call("POST", f"{T}/users/{u}/sessions/revoke-all", R, status=200)
    boss.call("POST", f"{T}/users/{u}/sessions/{uuid.UUID(int=2)}/revoke", R)
    for path, more in (("suspend", {}), ("platform-access/revoke", {}), ("mfa-reset", {}), ("password-reset", {}), ("password-link", {}), ("roles/MANAGER_SYSTEME/revoke", {}), ("capabilities", {"capability_code": extra})):
        boss.call("POST", f"{T}/users/{boss.id}/{path}", {**R, **more}, status=403)
    outsider = one("INSERT INTO users(email,full_name,password_hash,active) VALUES(:e,:n,'x',true) RETURNING id", e=f"prof-{RUN.lower()}@example.test", n=f"Prof {RUN}")[0]
    boss.call("GET", f"{T}/candidates?q={RUN}", status=200)
    boss.call("POST", f"{T}/users/{outsider}/platform-access", {"role_codes": [role["code"]], **R}, status=201)
    boss.call("POST", f"{T}/users/{outsider}/platform-access", {"role_codes": [role["code"]], **R}, status=409)
    boss.call("POST", f"{T}/users/{outsider}/platform-access/revoke", R, status=200)
    boss.call("POST", f"{T}/roles/{rid}/archive", R, status=200)
    boss.call("GET", f"{T}/users/{u}", status=200)
    sql("UPDATE user_device_sessions SET mfa_stepup_at=NULL WHERE user_id=:u", u=boss.id)
    boss.call("POST", f"{T}/users/{u}/suspend", R, status=403)
    boss.confirm()
    for p in (f"/platform/identities?q={RUN}", f"/platform/identities?q={RUN}&scope=SCHOOL", "/platform/identities?scope=X", f"/platform/identities?q={RUN}&status=PENDING",
              f"/platform/identities/{outsider}", f"/platform/identities/{uuid.UUID(int=3)}", f"/platform/access?q={RUN}", "/platform/identities?cursor=faux"):
        boss.call("GET", p)
    page = boss.call("GET", f"/platform/identities?q={RUN}&limit=1")
    nxt = boss.call("GET", f"/platform/identities?q={RUN}&limit=1&cursor={page['next_cursor']}"); LINES[-1] = "page 2 " + json.dumps(mask(nxt["items"]), ensure_ascii=False, sort_keys=True)
    check("comptes : la page suivante ne répète rien", nxt["items"][0]["id"] != page["items"][0]["id"], nxt)
    dash = boss.call("GET", "/platform/dashboard", status=200)
    check("tableau de bord : chiffres et points à regarder", {"kpis", "watchlist"} <= set(dash), dash)


# ---------------------------------------------------------------------------------------------------------- 4. messages
def announcements(boss: Platform, sid) -> None:
    print("\n== Annonces, boîte de réception, alertes")
    N = "/platform/notification-campaigns"
    target = {"type": "PLATFORM_USER", "user_id": boss.id}
    boss.call("POST", "/platform/inbox/push-subscriptions", {"provider": "FCM", "endpoint": f"appareil-{RUN}-{'x' * 30}", "device_label": "Téléphone"}, status=201)
    boss.call("POST", "/platform/inbox/push-subscriptions", {"provider": "FCM", "endpoint": f"appareil-{RUN}-{'x' * 30}", "device_label": "Téléphone"}, status=201)
    boss.call("POST", "/platform/inbox/push-subscriptions", {"provider": "MOCK", "endpoint": f"appareil-{RUN}"})
    device = boss.call("GET", "/platform/inbox/push-subscriptions", status=200)["items"][0]["id"]
    seen = boss.call("POST", N + "/preview", {"target": target}, status=200)
    check("un seul destinataire", seen["deliveries"] == 1, seen)
    for t in ({"type": "SCHOOLS", "school_ids": [str(sid)]}, {"type": "SCHOOLS", "school_ids": [str(uuid.UUID(int=4))]}, {"type": "SCHOOL_ROLE", "role_code": "INCONNU"}, {"type": "SCHOOL_ROLE"},
              {"type": "SCHOOL_USER"}, {"type": "PLATFORM_ROLE", "role_code": "MANAGER_SYSTEME"}):
        boss.call("POST", N + "/preview", {"target": t})
        if t.get("role_code") == "MANAGER_SYSTEME":
            LINES.pop()
    body = {"title": f"Annonce {RUN}", "body": "Le service sera en maintenance.", "target": target, "confirmed_recipients": 1, "link_path": "/console"}
    boss.confirm(); k = uuid.uuid4().hex
    sent = boss.call("POST", N, body, k=k, status=201)
    again = boss.call("POST", N, body, k=k)
    check("double envoi : une seule annonce", again.get("id") == sent["id"] and one("SELECT count(*) FROM platform_system_notifications WHERE title=:t", t=body["title"])[0] == 1, again)
    for bad in ({"confirmed_recipients": 0}, {"confirmed_recipients": None}, {"link_path": "//x.cd"}, {"expires_at": "2020-01-01T00:00:00Z"}):
        boss.call("POST", N, {**body, **bad})
    for p in (f"{N}?q={RUN}", f"{N}?q={RUN}&severity=INFO&status=SENT", f"{N}/{sent['id']}", f"{N}/{uuid.UUID(int=5)}", "/platform/inbox", "/platform/inbox?status=UNREAD&severity=INFO", "/platform/inbox?severity=X"):
        boss.call("GET", p)
    boss.call("GET", N + "/authors", status=200); LINES.pop()
    item = boss.call("GET", "/platform/inbox", status=200)["items"][0]["id"]
    boss.call("POST", f"/platform/inbox/{item}/read", status=200)
    boss.call("POST", f"/platform/inbox/{uuid.UUID(int=6)}/read", status=404)
    boss.call("POST", "/platform/inbox/read-all", status=200)
    boss.call("POST", f"/platform/inbox/push-subscriptions/{device}/revoke", status=200)
    boss.call("POST", f"/platform/inbox/push-subscriptions/{device}/revoke")
    boss.call("GET", "/platform/system/health/incidents", status=200); LINES.pop()
    who = {"email": f"alerte-{RUN.lower()}@example.test", "label": "Astreinte"}
    boss.call("POST", "/platform/system/health/alert-recipients", who); boss.call("POST", "/platform/system/health/alert-recipients", who)
    boss.call("POST", "/platform/system/health/alerts/test"); LINES.pop()
    A = school("N")
    me = actor_for("CAISSIER", A["id"], extra={"notifications.internal.read"}); c = as_(me)
    for m, p, b in (("GET", "/notifications/inbox", None), ("POST", "/notifications/push-subscriptions", {"provider": "FCM", "endpoint": f"ecole-{RUN}-{'y' * 30}"}), ("GET", "/notifications/push-subscriptions", None),
                    ("POST", "/notifications/push-test", None), ("GET", "/notifications/inbox?status=X", None), ("POST", "/notifications/inbox/read-all", None), ("GET", "/notifications/push/config", None)):
        r = c.request(m, API + p, json=b); note(f"{m} {p}", r.status_code, r.json())
        check(f"école : {m} {p}", r.status_code in ((200, 201) if "status=X" not in p else (422,)), r.text[:200])


# ---------------------------------------------------------------------------------------------------------- 5. imports
@lru_cache(None)
def template(kind) -> bytes:
    """The official file without its 2 000 prepared empty lines (faster to read and write)."""
    wb = load_workbook(BytesIO(build_template(kind))); ws = wb.worksheets[0]
    ws.protection.sheet = False; ws.delete_rows(6, ws.max_row)
    out = BytesIO(); wb.save(out)
    return out.getvalue()


def sheet_of(kind, rows) -> bytes:
    wb = load_workbook(BytesIO(template(kind))); ws = wb.worksheets[0]
    cols = {str(c.value): c.column for c in ws[5] if c.value}
    for i, row in enumerate(rows, 6):
        for h, v in row.items():
            ws.cell(i, cols[h], v)
    out = BytesIO(); wb.save(out)
    return out.getvalue()


def imports() -> None:
    print("\n== Imports : élèves, personnel, anciens paiements")
    A = school("I"); sid = A["id"]
    who = actor_for("GESTIONNAIRE", sid, extra={f"migration.{k}.{a}" for k in ("students", "staff", "finance_history") for a in ("analyze", "execute")} | {"schooling.student.create", "personnel.create"})
    c, M = as_(who), API + "/import"

    def go(method, path, body=None, status=None, data=None, k=True):
        r = c.request(method, M + path, json=body, content=data, headers=key() if k else {})
        try:
            out = r.json()
        except ValueError:
            out = f"{len(r.content) > 1000} octets"
        note(f"{method} import {path}", r.status_code, out)
        if status:
            check(f"import {method} {path.split('?')[0].split('/')[1]}/{path.split('?')[0].split('/')[-1]} → {status}", r.status_code == status, f"{r.status_code} {r.text[:300]}")
        return out

    klass = one("SELECT label FROM school_classes WHERE id=:i", i=A["classes"]["PRIMAIRE"])[0]
    base = {"Nom*": "KABEYA", "Postnom*": "MUKENDI", "Sexe*": "F", "Classe*": klass, "Date inscription": "07/09/2026"}
    pupils = [{**base, "Prénom*": "Grace", "Nom responsable": "Papa Kabeya", "Téléphone responsable": "0812345678", "École de provenance": "EP Lumière"}, {**base, "Prénom*": "Jean", "Sexe*": "M", "Observation": "RAS"}]
    analyze = f"/students/analyze?filename=e.xlsx&academic_year_id={A['year']}"
    ok = {"accept_warnings": False, "confirm_separate_households": True}
    bad = go("POST", analyze, data=sheet_of("STUDENTS", [{**base, "Prénom*": "Sans classe", "Classe*": "INCONNUE"}]), status=200)
    go("POST", f"/students/batches/{bad['batch_id']}/execute", ok, status=409)
    one_, two = (go("POST", analyze, data=sheet_of("STUDENTS", pupils), status=200) for _ in range(2))
    go("POST", f"/students/batches/{one_['batch_id']}/execute", {**ok, "confirm_separate_households": False}, status=409)
    go("POST", f"/students/batches/{one_['batch_id']}/execute", ok, status=200)
    go("POST", f"/students/batches/{one_['batch_id']}/execute", ok, status=200)
    go("POST", f"/students/batches/{two['batch_id']}/execute", ok, status=409)
    got = sql("""SELECT s.first_name, e.enrolled_on::text, e.enrollment_kind, e.origin_school, e.status, f.contact_status,
                        (SELECT count(*) FROM family_guardians g WHERE g.family_id=f.id) FROM students s JOIN enrollments e ON e.student_id=s.id JOIN families f ON f.id=s.family_id
                 WHERE s.school_id=:s AND s.last_name='KABEYA' ORDER BY s.first_name""", s=sid).fetchall()
    note("élèves importés", 0, [list(x) for x in got])
    check("deux élèves, deux foyers, la vraie date d'inscription", len(got) == 2 and all(x[1] == "2026-09-07" for x in got), got)
    warn = go("POST", analyze, data=sheet_of("STUDENTS", pupils[:1]), status=200)
    go("POST", f"/students/batches/{warn['batch_id']}/execute", ok, status=409)
    go("POST", f"/batches/students/{warn['batch_id']}/cancel", {"reason": "Doublon"}, status=200)
    go("POST", f"/batches/students/{one_['batch_id']}/cancel", {"reason": "Trop tard"}, status=409)
    go("POST", f"/batches/autre/{one_['batch_id']}/cancel", {"reason": "Inconnu"})
    go("GET", "/students/batches", status=200); go("GET", "/batches/students", status=200); go("GET", "/batches/autre")
    go("GET", f"/batches/students/{one_['batch_id']}/control-report.xlsx", status=200)
    agents = [{"Matricule*": f"AG-{RUN}", "Nom*": "ILUNGA", "Prénom": "Marie", "Sexe": "F", "Catégorie*": "ENSEIGNANT", "Statut": "ACTIVE", "Date engagement": "01/09/2020"}]
    s1, s2 = (go("POST", "/staff/analyze?filename=p.xlsx", data=sheet_of("STAFF", agents), status=200) for _ in range(2))
    go("POST", f"/staff/batches/{s1['batch_id']}/execute", {}, status=200); go("POST", f"/staff/batches/{s1['batch_id']}/execute", {}, status=200)
    go("POST", f"/staff/batches/{s2['batch_id']}/execute", {}, status=409)
    go("POST", f"/staff/batches/{uuid.UUID(int=7)}/execute", {}, status=404); go("GET", "/batches/staff", status=200)

    fee, st = uuid.uuid4(), A["pupils"]["PRIMAIRE"]; st = st["student"] if isinstance(st, dict) else st
    enr, mat = one("SELECT e.id, s.matricule FROM enrollments e JOIN students s ON s.id=e.student_id WHERE s.id=:s", s=st)
    sql("INSERT INTO fee_types(id,school_id,code,label,periodicity,default_currency,regulatory,enabled) VALUES(:i,:s,'MINERVAL','Minerval','MONTHLY','USD',false,true)", i=fee, s=sid)
    for n, (label, due) in enumerate((("Septembre", "2026-09-30"), ("Octobre", "2026-10-31")), 1):
        sql("""INSERT INTO finance_charges(school_id,enrollment_id,label,currency,net_amount,paid_amount,periodicity,period_label,period_order,due_date,fee_type_id)
               VALUES(:s,:e,:l,'USD',30,0,'MONTHLY',:l,:o,:d,:f)""", s=sid, e=enr, l=label, o=n, d=due, f=fee)
    pay = {"Année scolaire*": "2026-2027", "Matricule élève*": mat, "Frais*": "Minerval", "Période": "Septembre", "Montant*": 40, "Devise*": "USD", "Date paiement*": "01/10/2026", "Référence historique": f"CAH-{RUN}", "Observation": "Cahier"}
    F = "/finance-history"
    f1, f2 = (go("POST", F + "/analyze?filename=f.xlsx", data=sheet_of("FINANCE_HISTORY", [pay]), status=200) for _ in range(2))
    go("POST", F + "/analyze?filename=f.xlsx", data=sheet_of("FINANCE_HISTORY", [{**pay, "Montant*": 4000}, {**pay, "Matricule élève*": mat[:-1] + "Z"}]), status=200)
    row = one("SELECT id FROM financial_history_import_rows WHERE school_id=:s AND status='ERROR' ORDER BY row_number DESC LIMIT 1", s=sid)[0]
    go("GET", f"{F}/rows/{row}/suggestions", status=200); go("GET", f"{F}/rows/{uuid.UUID(int=8)}/suggestions")
    go("POST", f"{F}/batches/{f1['batch_id']}/execute", {"confirm_outside_cash": True}, status=409)
    yes = {"confirm_outside_cash": True, "accept_warnings": True}
    go("POST", f"{F}/batches/{f1['batch_id']}/execute", {**yes, "confirm_outside_cash": False})
    go("POST", f"{F}/batches/{f1['batch_id']}/execute", yes, status=200); go("POST", f"{F}/batches/{f1['batch_id']}/execute", yes, status=200)
    go("POST", f"{F}/batches/{f2['batch_id']}/execute", yes, status=409)
    got = sql("SELECT c.label, r.amount::text, r.reason, r.reference FROM finance_charge_regularizations r JOIN finance_charges c ON c.id=r.charge_id WHERE r.school_id=:s ORDER BY c.period_order", s=sid).fetchall()
    note("reprise", 0, [list(x) for x in got])
    check("40 USD : septembre soldé, 10 en octobre, rien en caisse", [float(x[1]) for x in got] == [30, 10] and one("SELECT count(*) FROM finance_payments WHERE school_id=:s", s=sid)[0] == 0, got)
    go("GET", "/batches/finance-history", status=200); go("GET", f"/batches/finance-history/{f1['batch_id']}/control-report.xlsx", status=200); go("GET", "/contracts", status=200)
    note("journal des imports", 0, [list(x) for x in sql("SELECT action, reason, old_json, new_json FROM audit_events WHERE school_id=:s AND action LIKE '%IMPORT%' ORDER BY occurred_at, action", s=sid)])


# ---------------------------------------------------------------------------------------------------------- 6. roles
def policies() -> None:
    print("\n== Rôles d'une école : réglage, accord d'une deuxième personne, conversion")
    sid = school("R")["id"]; X = API + "/access"
    a, b = actor_for("ADMIN_SYSTEME_ECOLE", sid), actor_for("ADMIN_SYSTEME_ECOLE", sid)
    admin = one("SELECT id FROM rbac_roles WHERE code='ADMIN_SYSTEME_ECOLE' AND school_id IS NULL")[0]
    for who in (a, b):
        aid = one("INSERT INTO rbac_assignments(user_id,role_id,school_id,membership_id,reason) VALUES(:u,:r,:s,:m,'CI') RETURNING id", u=who.user_id, r=admin, s=sid, m=who.membership_id)[0]
        sql("INSERT INTO rbac_assignment_scopes(assignment_id,scope_type,scope_value) VALUES(:i,'SCHOOL',NULL)", i=aid)

    def go(who, method, path, body=None, status=None, keep=True):
        r = as_(who).request(method, X + path, json=body, headers=key()); out = r.json()
        note(f"{method} access {path}", r.status_code, out if keep else "")
        if status:
            check(f"accès {method} /{path.split('/')[1]}/…/{path.split('/')[-1]} → {status}", r.status_code == status, f"{r.status_code} {r.text[:300]}")
        return r.status_code, out

    cashier = one("SELECT id FROM rbac_roles WHERE code='CAISSIER' AND school_id IS NULL")[0]
    _, pol = go(a, "GET", f"/roles/{cashier}/policy", status=200)
    have = sorted(pol.get("effective") or pol.get("capabilities") or [])
    have = [c["code"] if isinstance(c, dict) else c for c in have]
    why = {"reason": "Réglage de l’essai CI"}
    go(a, "PUT", f"/roles/{cashier}/policy", {"capabilities": have, **why}, status=200)
    drop = next((c for c in have if c.startswith("schooling.")), have[0])
    go(a, "PUT", f"/roles/{cashier}/policy", {"capabilities": [c for c in have if c != drop], **why})
    go(a, "PUT", f"/roles/{cashier}/policy", {"capabilities": [c for c in have if c != drop], "acknowledge_warnings": True, **why})
    go(a, "PUT", f"/roles/{cashier}/policy", {"capabilities": have + ["access.roles.manage"], "acknowledge_warnings": True, **why})
    go(a, "GET", f"/roles/{cashier}/policy", status=200)
    _, rules = go(a, "GET", "/sod", status=200)
    for r in rules["items"][:3]:
        go(a, "PUT", f"/sod/{r['code']}", {"effect": "REQUIRE_APPROVAL", **why})
    go(a, "PUT", "/sod/INCONNUE", {"effect": "WARN", **why}, status=404)
    for role in ("ENSEIGNANT", "GESTIONNAIRE", "INTENDANT"):
        rid = one("SELECT id FROM rbac_roles WHERE code=:c AND school_id IS NULL", c=role)[0]
        person = actor_for(role, sid)
        for r in (rid, cashier):
            go(a, "POST", f"/members/{person.membership_id}/roles", {"role_id": str(r), "acknowledge_warnings": True, **why})
    _, asked = go(a, "GET", "/requests?status=ALL", status=200)
    for i, r in enumerate([x for x in asked["items"] if x["status"] == "PENDING"]):
        go(a, "POST", f"/requests/{r['id']}/approve", why)
        go(b, "POST", f"/requests/{r['id']}/{'approve' if i % 2 == 0 else 'reject'}", why)
    st, made = go(a, "POST", "/roles", {"label": f"Caisse bis {RUN}", "capabilities": have, "clone_from_role_id": str(cashier)})
    if st == 201:
        rid = made.get("id") or made.get("role_id")
        person = actor_for("CAISSIER", sid)
        go(a, "POST", f"/members/{person.membership_id}/roles", {"role_id": str(rid), "acknowledge_warnings": True, **why})
        go(a, "GET", f"/roles/{rid}/conversion-preview?standard_role_id={cashier}", status=200)
        go(a, "POST", f"/roles/{rid}/convert", {"standard_role_id": str(cashier), **why})
    go(a, "GET", "/roles", status=200); go(a, "GET", "/journal", status=200); go(a, "GET", "/members", status=200)


def platform_part() -> None:
    boss = entering()
    sid = schools(boss)
    team(boss)
    announcements(boss, sid)
    # the whole journal of the platform account, in order: what was written, with its reason, never a secret
    lines = sql("SELECT action, entity_type, reason, old_json, new_json FROM audit_events WHERE actor_user_id=:u ORDER BY occurred_at, action, id", u=boss.id).fetchall()
    note("journal de la plateforme", len(lines), sorted(json.dumps(mask(list(x)), ensure_ascii=False, sort_keys=True, default=str) for x in lines))
    out = [list(x) for x in sql("SELECT kind, audience_type, template_code, count(*) FROM communication_messages GROUP BY 1,2,3 ORDER BY 1,2,3")]
    note("messages demandés", len(out), out)
    check("aucun mot de passe provisoire dans le journal", not any("temporary_password" in str(x) for x in lines))


def main() -> int:
    if os.environ.get("EDUSYNC_PART") != "SCHOOL":              # the two halves need nothing from each other
        platform_part()
    if os.environ.get("EDUSYNC_PART") != "PLATFORM":
        imports()
        policies()
    H.CLIENT.__exit__(None, None, None)
    if os.environ.get("EDUSYNC_TRANSCRIPT"):
        Path(os.environ["EDUSYNC_TRANSCRIPT"]).write_text("\n".join(LINES) + "\n", encoding="utf-8")
    fails = [r for r in H.RESULTS if r[0] == "FAIL"]
    print(f"\n{len(H.RESULTS) - len(fails)}/{len(H.RESULTS)} PASS · {len(fails)} FAIL")
    return 1 if fails else 0


if __name__ == "__main__":
    raise SystemExit(main())
