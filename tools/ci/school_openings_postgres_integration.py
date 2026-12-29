"""« Créer mon école » — real HTTP, real PostgreSQL with its row-level rules (owner, 2026-12-28).

Anybody asks without an account; only the platform reads, accepts and refuses. Checks: the public door, the same request
twice, the managers told, the rights and the recent code, the school really opened with its modules and its administrator who
signs in, the replay, two managers at once, the refusal, and that the school's own database role sees nothing.

    python tools/local/isolated_db.py env <db> -- ../.venv/Scripts/python.exe ../tools/ci/school_openings_postgres_integration.py
CI=true, localhost only. Exits 1 on any FAIL.
"""
from __future__ import annotations

import os
import sys
import threading
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
os.environ["EDUSYNC_PUSH_PROVIDER"] = "fake"
os.environ["EDUSYNC_EMAIL_PROVIDER"] = "disabled"        # first without e-mail, then with it (below)
from three_roles_postgres_integration import APP, CLIENT, ENGINE, RESULTS, RUN, actor_for, as_, check, one as line, sql  # noqa: E402
from sqlalchemy import create_engine, text  # noqa: E402
from edusync.adapters import postgres_school_openings as adapter  # noqa: E402
from edusync.bootstrap.settings import Settings  # noqa: E402
from edusync.modules.communications import worker  # noqa: E402
from edusync.shared.messaging.ports import SENT, SendResult  # noqa: E402
from edusync.bootstrap.dependencies import require_platform_actor  # noqa: E402
from edusync.shared.application.context import ActorContext  # noqa: E402

ACTOR: dict[str, ActorContext] = {}
APP.dependency_overrides[require_platform_actor] = lambda: ACTOR["now"]
READ, CREATE, BOOT, MODULES = "platform.schools.read", "platform.schools.create", "platform.school_admin.bootstrap", "platform.school_modules.manage"
ASK, DESK, TAG = "/api/v1/school-openings", "/api/v1/platform/school-openings", RUN.lower()


def one(query: str, **params):
    row = line(query, **params)
    return row[0] if row else None


def person(caps: set[str], *, fresh: bool = True) -> ActorContext:
    uid, sid = uuid.uuid4(), uuid.uuid4()
    sql("INSERT INTO users(id,email,full_name,password_hash,active,version) VALUES(:i,:e,'Plateforme','x',true,1)", i=uid, e=f"op-{uid.hex[:8]}@example.test")
    sql("INSERT INTO user_device_sessions(id,user_id,token_hash,user_version,mfa_stepup_at) VALUES(:i,:u,:h,1,CASE WHEN :up THEN now() END)",
        i=sid, u=uid, h=uuid.uuid4().hex + uuid.uuid4().hex, up=fresh)
    return ActorContext(user_id=uid, school_id=None, membership_id=None, permissions=frozenset(caps), session_id=sid)


def ask(name: str, **other):
    body = {"school_name": f"{name} {RUN}", "province": "Haut-Katanga", "city": "Lubumbashi", "person_name": "Aline Mbuyi", "person_function": "Préfet",
            "phone": "081 234 56 78", "email": f"aline-{name.lower()}-{TAG}@example.test", "finance": True, "pedagogy": False, "parents": False, **other}
    return CLIENT.post(ASK, json=body)


def decide(opening, what: str, body=None, key=None):
    return CLIENT.post(f"{DESK}/{opening}/{what}", json=body, headers={"Idempotency-Key": key or uuid.uuid4().hex})


def id_of(reference: str):
    return one("SELECT id FROM school_opening_requests WHERE reference=:r", r=reference)


def rings() -> list[tuple[str, str, bool]]:
    """What the communications worker, under its own database role, makes the phones ring."""
    heard: list[tuple[str, str, bool]] = []

    class Phone:
        code = "fake"

        async def send_push(self, *, token, title, body, link, data):
            heard.append((title, link, data.get("urgent") == "1"))
            return SendResult(SENT, provider_message_id=uuid.uuid4().hex)
    worker.build_push_provider = lambda cfg: Phone()
    cfg, engine = Settings(), create_engine(os.environ["EDUSYNC_WORKER_DATABASE_URL"], future=True)
    while worker.dispatch_pending(cfg, engine):
        pass
    for _ in range(300):
        if not worker.run_once(cfg, None, engine):
            break
    return heard


def main() -> None:
    manager = person({READ, CREATE, BOOT, MODULES})
    sql("""INSERT INTO rbac_assignments(user_id,role_id,active) SELECT :u,id,true FROM rbac_roles WHERE code='MANAGER_SYSTEME' AND school_id IS NULL""", u=manager.user_id)
    schools = one("SELECT count(*) FROM schools")

    ACTOR["now"] = manager
    phone = CLIENT.post("/api/v1/platform/inbox/push-subscriptions", json={"provider": "FCM", "endpoint": f"phone-{uuid.uuid4().hex}{uuid.uuid4().hex}", "device_label": "android"})
    check("the manager asks to be rung on this phone", phone.status_code in (200, 201), phone.text[:200])
    first = ask("Espoir")
    check("anybody asks, without an account", first.status_code == 201 and first.json()["reference"].startswith("DEM-"), first.text)
    ref = first.json()["reference"]
    check("asking again gives the same number", ask("Espoir").json().get("reference") == ref)
    check("one single request kept", one("SELECT count(*) FROM school_opening_requests WHERE reference=:r", r=ref) == 1)
    check("nothing is created before the decision", one("SELECT count(*) FROM schools") == schools)
    check("the manager is told once in EduSync", one("SELECT count(*) FROM notifications WHERE user_id=:u AND title LIKE :t", u=manager.user_id, t=f"%Espoir {RUN}%") == 1)
    check("and by e-mail", one("SELECT count(*) FROM communication_messages WHERE template_code='SCHOOL_OPENING' AND subject LIKE :t", t=f"%Espoir {RUN}%") == 1)
    heard = [h for h in rings() if h[0] == f"Nouvelle école : Espoir {RUN}"]
    check("the phone of the manager rings once, at once, and leads to the requests", heard == [(f"Nouvelle école : Espoir {RUN}", "/?demandes=1", True)], str(heard))
    robot = ask("Robot", website="http://spam")
    check("a robot is thanked and forgotten", robot.status_code == 201 and one("SELECT count(*) FROM school_opening_requests WHERE school_name LIKE 'Robot %'") == 0, robot.text)
    wrong = ask("Vide", province="")
    check("an incomplete request is refused in plain words", wrong.status_code == 422 and "province" in wrong.text, wrong.text)

    ACTOR["now"] = person(set())
    check("without the right, nothing is read", CLIENT.get(DESK).status_code == 403)
    ACTOR["now"] = person({READ})
    seen = CLIENT.get(DESK).json()
    check("reading only: the request, not the decision", any(i["reference"] == ref for i in seen["items"]) and not seen["can_decide"], str(seen)[:300])
    check("only a manager is offered the alert", seen["told"] is False)
    ACTOR["now"] = manager
    check("the manager is", CLIENT.get(DESK).json()["told"] is True)
    ACTOR["now"] = person({READ})
    check("reading does not accept", decide(id_of(ref), "accept").status_code == 403)
    ACTOR["now"] = person({READ, CREATE})
    check("creating without giving the administrator is refused", decide(id_of(ref), "accept").status_code == 403)

    ACTOR["now"] = manager
    check("a decision needs its key", CLIENT.post(f"{DESK}/{id_of(ref)}/accept").status_code == 400)
    key = uuid.uuid4().hex
    opened = decide(id_of(ref), "accept", key=key)
    body = opened.json()
    check("accepted: the school is open", opened.status_code == 200 and body["account"] == "CREATED", opened.text)
    sid = body["school_id"]
    row = one("SELECT name||'|'||status||'|'||province||'|'||contact_phone FROM schools WHERE id=:s", s=sid)
    check("with what the person wrote", row == f"Espoir {RUN}|ACTIVE|Haut-Katanga|+243812345678", str(row))
    has = lambda s, m: one("SELECT count(*) FROM saas_entitlements WHERE school_id=:s AND module_code=:m AND status='ACTIVE'", s=s, m=m) == 1  # noqa: E731
    check("with the module asked, and not the others", has(sid, "FINANCE") and not has(sid, "ACADEMIC") and not has(sid, "PARENT_PORTAL"))
    check("its administrator holds the role", one("""SELECT count(*) FROM rbac_assignments a JOIN users u ON u.id=a.user_id WHERE a.school_id=:s AND a.active
                                                      AND u.email=:e""", s=sid, e=f"aline-espoir-{TAG}@example.test") == 1)
    secret = body["temporary_password"]
    entered = CLIENT.post("/api/v1/auth/login", json={"email": f"aline-espoir-{TAG}@example.test", "password": secret}) if secret else None
    check("who signs in with the password shown once", entered is not None and entered.status_code == 200, entered.text[:200] if entered is not None else "aucun")
    head = lambda: as_(actor_for("ADMIN_SYSTEME_ECOLE", sid))  # noqa: E731
    trial = head().get("/api/v1/subscription/account").json().get("trial") or {}
    check("the school reads its 30 free days, its formula and its price", (trial.get("days_left"), trial.get("formula"), trial.get("monthly_price")) == (30, "Finance", "30"), str(trial))
    check("and finds them in its menu", "subscription" in [n["key"] for n in head().get("/api/v1/access/me").json().get("navigation", [])])
    again = decide(id_of(ref), "accept", key=key)
    check("replayed: the same school, the password is gone", again.status_code == 200 and again.json()["school_id"] == sid and again.json()["temporary_password"] is None, again.text)
    check("the password is kept nowhere", bool(secret) and one("SELECT count(*) FROM idempotency_registry WHERE CAST(response_json AS text) LIKE :p", p=f"%{secret}%") == 0)
    check("a second decision is refused", decide(id_of(ref), "accept").status_code == 409 and decide(id_of(ref), "refuse", {"reason": "Trop tard"}).status_code == 409)
    check("the decision is in the journal", one("SELECT count(*) FROM audit_events WHERE action='SCHOOL_OPENING_ACCEPTED' AND school_id=:s", s=sid) == 1)

    full = ask("Complet", pedagogy=True, parents=True).json()["reference"]
    ACTOR["now"] = person({READ, CREATE, BOOT})
    check("another formula needs the right over the modules", decide(id_of(full), "accept").status_code == 403)
    ACTOR["now"] = manager
    codes: list[int] = []
    pair = [threading.Thread(target=lambda: codes.append(decide(id_of(full), "accept").status_code)) for _ in range(2)]
    [t.start() for t in pair]; [t.join() for t in pair]
    check("two managers at once open one school", sorted(codes) == [200, 409] and one("SELECT count(*) FROM schools WHERE name=:n", n=f"Complet {RUN}") == 1, str(codes))
    sid2 = one("SELECT id FROM schools WHERE name=:n", n=f"Complet {RUN}")
    check("with the three modules", all(has(sid2, m) for m in ("FINANCE", "ACADEMIC", "PARENT_PORTAL")))

    second = ask("Annexe", email=f"aline-espoir-{TAG}@example.test").json()["reference"]
    item = next(i for i in CLIENT.get(DESK).json()["items"] if i["reference"] == second)
    check("the manager sees that the address is known", item["known_account"] is True)
    joined = decide(id_of(second), "accept").json()
    check("a known account keeps its password", joined.get("account") == "EXISTING" and joined.get("temporary_password") is None, str(joined))

    adapter.email_available = lambda settings: True          # the e-mail is connected
    invited = decide(id_of(ask("Courriel").json()["reference"]), "accept").json()
    check("with e-mail: a link leaves, no password is shown", invited.get("invitation_sent") is True and invited.get("temporary_password") is None, str(invited))
    check("the link is waiting for the person", one("""SELECT count(*) FROM communication_messages m JOIN communication_recipients d ON d.message_id=m.id
        WHERE m.template_code='ACCOUNT_INVITATION' AND d.email=:e AND d.secret_ciphertext IS NOT NULL""", e=f"aline-courriel-{TAG}@example.test") == 1)

    no = decide(id_of(ask("Refus").json()["reference"]), "refuse", {"reason": "Numéro injoignable"})
    check("refused: the person is told by e-mail, with the reason", no.json().get("told") is True and one("""SELECT count(*) FROM communication_messages m
        JOIN communication_recipients d ON d.message_id=m.id WHERE m.template_code='SCHOOL_OPENING_ANSWER' AND d.email=:e AND m.body LIKE '%Motif : Numéro injoignable%'""",
        e=f"aline-refus-{TAG}@example.test") == 1, no.text)

    ACTOR["now"] = person({"platform.billing.read"})
    trials = CLIENT.get("/api/v1/platform/billing/trials").json()
    check("the platform sees the trials", any(t["school_id"] == sid and t["days_left"] == 30 and t["phone"] == "+243812345678" for t in trials), str(trials)[:300])
    check("the schools opened before have none", one("SELECT count(*) FROM saas_trials t WHERE NOT EXISTS (SELECT 1 FROM school_opening_requests r WHERE r.school_id=t.school_id)") == 0)
    sql("UPDATE saas_trials SET starts_on=starts_on-60,ends_on=ends_on-60 WHERE school_id=:s", s=sid)
    over = head().get("/api/v1/subscription/account").json()["trial"]
    check("once over, it says 0 day and closes nothing", over["days_left"] == 0 and has(sid, "FINANCE") and one("SELECT status FROM schools WHERE id=:s", s=sid) == "ACTIVE", str(over))
    ACTOR["now"] = manager

    no = ask("Refus").json()["reference"]
    check("a refusal without a reason is refused", decide(id_of(no), "refuse", {"reason": "non"}).status_code == 422)
    check("refused with a reason", decide(id_of(no), "refuse", {"reason": "Ce n’est pas une école"}).status_code == 200)
    gone = CLIENT.get(DESK + "?status=REFUSED").json()["items"]
    check("the reason stays readable", any(i["reference"] == no and i["refused_reason"] == "Ce n’est pas une école" for i in gone))
    check("no school came from it", one("SELECT count(*) FROM schools WHERE name=:n", n=f"Refus {RUN}") == 0)

    with ENGINE.begin() as c:
        c.execute(text("SET LOCAL ROLE edusync_tenant"))
        try:
            with c.begin_nested():
                c.execute(text("SELECT 1 FROM school_opening_requests LIMIT 1")).all()
            blind = False
        except Exception as exc:  # noqa: BLE001
            blind = "permission denied" in str(exc).lower() or "droit refus" in str(exc).lower()
        try:
            with c.begin_nested():
                c.execute(text("SELECT 1 FROM saas_trials LIMIT 1")).all()
            blind = False
        except Exception as exc:  # noqa: BLE001
            blind = blind and ("permission denied" in str(exc).lower() or "droit refus" in str(exc).lower())
    check("a school's own database role sees nothing", blind)
    bad = [name for result, name in RESULTS if result == "FAIL"]
    print(f"SCHOOL-OPENINGS: {len(RESULTS) - len(bad)}/{len(RESULTS)} PASS")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
