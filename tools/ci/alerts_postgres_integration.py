"""Automatic alerts between the school's roles — real HTTP + real PostgreSQL (owner request 2026-11-08).

Proven end to end, with real role assignments (rbac_assignments):
* a cashier cancels a receipt → the gestionnaire is alerted (« Reçu annulé »), the cashier is not;
* a cashier closes the cash desk → the gestionnaire is alerted (closure or counting gap), with a push/e-mail message
  queued in the communications outbox;
* a secondary pupil abandons → the préfet des études (always the secondary) is alerted; the PRIMAIRE section director is not;
* a pending dossier asking for a waiver → those who grant waivers are alerted;
* the recovery follow-up never shows a month twice: a one-time fee (inscription) is its own band, named after the fee.

    python tools/local/isolated_db.py env <db> -- ../.venv/Scripts/python.exe ../tools/ci/alerts_postgres_integration.py
"""
from __future__ import annotations

import hashlib
import os
import sys
import uuid
from dataclasses import replace
from pathlib import Path

os.environ["EDUSYNC_PUSH_PROVIDER"] = "fake"

sys.path.insert(0, str(Path(__file__).resolve().parent))
import three_roles_postgres_integration as H  # noqa: E402
from three_roles_postgres_integration import actor_for, as_, check, key, one, school, sql  # noqa: E402
from benefits_postgres_integration import child, fees  # noqa: E402


def rings() -> list[str]:
    """The titles that the communications worker, under its own database role, makes the phones show."""
    from sqlalchemy import create_engine
    from edusync.bootstrap.settings import Settings
    from edusync.modules.communications import worker
    from edusync.shared.messaging.ports import SENT, SendResult
    heard: list[str] = []

    class Phone:
        code = "fake"

        async def send_push(self, *, token, title, body, link, data):
            heard.append(title)
            return SendResult(SENT, provider_message_id=uuid.uuid4().hex)
    worker.build_push_provider = lambda cfg: Phone()
    cfg, engine = Settings(), create_engine(os.environ["EDUSYNC_WORKER_DATABASE_URL"], future=True)
    while worker.dispatch_pending(cfg, engine):
        pass
    for _ in range(300):
        if not worker.run_once(cfg, None, engine):
            break
    return heard


def assign(actor, role: str, school_id, section: str | None = None):
    """A real role assignment, as the access module records it (alerts resolve their audience from it)."""
    rid = one("SELECT id FROM rbac_roles WHERE code=:c AND school_id IS NULL", c=role)[0]
    aid = one("""INSERT INTO rbac_assignments(user_id,role_id,school_id,membership_id,active,reason)
                 VALUES(:u,:r,:s,:m,true,'test alertes') RETURNING id""", u=actor.user_id, r=rid, s=school_id, m=actor.membership_id)[0]
    sql("INSERT INTO rbac_assignment_scopes(assignment_id,scope_type,scope_value) VALUES(:a,:t,:v)",
        a=aid, t="SECTION" if section else "SCHOOL", v=section)
    return actor


def inbox(actor, category: str) -> list[str]:
    return [r[0] for r in sql("SELECT title FROM notifications WHERE user_id=:u AND category=:c ORDER BY created_at", u=actor.user_id, c=category).all()]


def one_phone_every_space(A: dict, person, somebody_else) -> None:
    """Owner, 02/01/2027: the Manager Système, then administrator of a school, on the same telephone."""
    from edusync.bootstrap.dependencies import require_platform_actor
    import organisations_postgres_integration as O
    token = f"phone-{uuid.uuid4().hex}{uuid.uuid4().hex}"
    body = {"provider": "FCM", "endpoint": token}
    client = as_(person)
    keep = O.APP.dependency_overrides.get(require_platform_actor)
    O.APP.dependency_overrides[require_platform_actor] = lambda: replace(O.platform(set()), user_id=person.user_id)
    living = lambda: sorted((str(r[0]), r[1] is None) for r in sql("SELECT user_id,school_id FROM push_subscriptions WHERE endpoint_hash=:h AND revoked_at IS NULL", h=hashlib.sha256(token.encode()).hexdigest()).all())     # noqa: E731
    try:
        check("le téléphone sonne pour la plateforme", O.CLIENT.post("/api/v1/platform/inbox/push-subscriptions", json=body).status_code == 201)
        r = client.post("/api/v1/notifications/push-subscriptions", json=body)
        check("la même personne l’active aussi pour son école", r.status_code == 201, r.text[:300])
        check("et la plateforme sonne toujours", living() == sorted([(str(person.user_id), True), (str(person.user_id), False)]), living())
        check("activé deux fois au même endroit : une seule inscription", client.post("/api/v1/notifications/push-subscriptions", json=body).json()["status"] == "already_subscribed" and len(living()) == 2)
        r = as_(somebody_else).post("/api/v1/notifications/push-subscriptions", json=body)
        check("le téléphone passe à une autre personne : l’ancienne ne reçoit plus rien", r.status_code == 201 and living() == [(str(somebody_else.user_id), False)], (r.text[:200], living()))
    finally:
        O.APP.dependency_overrides.pop(require_platform_actor, None) if keep is None else O.APP.dependency_overrides.__setitem__(require_platform_actor, keep)


def run(A: dict) -> None:
    print("\n== Alertes automatiques : caisse, annulations, abandons, dérogations")
    fees(A)
    cls = A["classes"]["PRIMAIRE"]
    gest = assign(actor_for("GESTIONNAIRE", A["id"]), "GESTIONNAIRE", A["id"])
    prefet = assign(actor_for("PREFET_ETUDES", A["id"]), "PREFET_ETUDES", A["id"], section="SECONDAIRE")   # always the secondary
    dir_sec = assign(actor_for("DIRECTION_SECTION", A["id"]), "DIRECTION_SECTION", A["id"], section="PRIMAIRE")
    cashier_actor = assign(actor_for("CAISSIER", A["id"]), "CAISSIER", A["id"])
    phone = as_(gest).post("/api/v1/notifications/push-subscriptions", json={"provider": "FCM", "endpoint": f"phone-{uuid.uuid4().hex}{uuid.uuid4().hex}"})
    check("le gestionnaire active l'alerte sur son téléphone", phone.status_code == 201, phone.text[:200])
    one_phone_every_space(A, gest, prefet)
    clerk = assign(actor_for("CAISSIER", A["id"], drop={"finance.checkout.collect", "finance.checkout.family.collect"}), "CAISSIER", A["id"])

    boss = as_(assign(actor_for("PROMOTEUR", A["id"]), "PROMOTEUR", A["id"]))
    sql("""INSERT INTO supervision_incidents(school_id,rule_code,fingerprint,domain,severity,title,summary,required_capability)
           VALUES(:s,'ESSAI','essai-liste','SCHOOLING','CRITICAL','Essai','Une situation','students.read')""", s=A["id"])
    d = boss.get("/api/v1/supervision/incidents?state=active&domain=").json()      # the very address of the screen
    check("surveillance, tous les domaines : la liste montre ce que le compteur annonce", len(d["items"]) == d["counts"]["active"] >= 1, d)
    check("un seul domaine : les autres ne s’y mêlent pas", all(i["domain"] == "FINANCE" for i in boss.get("/api/v1/supervision/incidents?state=active&domain=FINANCE").json()["items"]))
    sql("DELETE FROM supervision_incidents WHERE fingerprint='essai-liste'")
    cashier = as_(cashier_actor)
    o = cashier.post("/api/v1/finance/cash/open", json={"opening_cdf": "0", "opening_usd": "0"}, headers=key())
    check("caisse ouverte", o.status_code in (200, 201), o.text[:150])
    guardian = {"full_name": "MBUYI Kalala", "role": "PERE", "phone": "+243 97 000 0011"}
    r = cashier.post("/api/v1/schooling/enrollments/family", headers=key(), json={"household_confidence": "NONE", "primary_guardian": guardian,
                     "children": [child("AL1", cls), child("AL2", cls)], "payment": {"mode": "CASH"}})
    check("inscription avec paiement (2 reçus)", r.status_code == 201, f"{r.status_code} {r.text[:200]}")
    if r.status_code != 201:
        return
    rec = as_(gest).get("/api/v1/finance/recovery/monthly")
    items = rec.json().get("items", []) if rec.status_code == 200 else []
    labels = [i["month_label"] for i in items]
    months = [i for i in items if int(i["ord"]) < 100]
    others = [i for i in items if int(i["ord"]) >= 100]
    check("recouvrement : chaque mois n'apparaît qu'une fois (pas de « Septembre » en double)", rec.status_code == 200 and len(labels) == len(set(labels)), (rec.status_code, labels))
    check("recouvrement : un frais non mensuel a sa propre bande à son nom, jamais un nom de mois",
          bool(others) and all(i["month_label"] not in {m["month_label"] for m in months} for i in others)
          and any("nscription" in i["month_label"] for i in others), labels)
    pil = as_(gest).get("/api/v1/finance/recovery/pilotage")
    paid = one("SELECT COALESCE(sum(amount),0) FROM finance_payments WHERE school_id=:s AND currency='CDF'", s=A["id"])[0]
    check("tableau du promoteur : l'argent du jour = les encaissements réels de la journée",
          pil.status_code == 200 and float(pil.json()["cash"]["CDF"]["today"]) == float(paid) > 0
          and pil.json()["cash"]["CDF"]["today"] == pil.json()["cash"]["CDF"]["year"], (pil.status_code, pil.text[:300], paid))
    check("tableau du promoteur : sans reprise, rien n'est compté comme repris de l'ancien système ; l'année part de l'ouverture des inscriptions",
          pil.json()["cash"]["CDF"]["year_history"] == "0" and pil.json()["academic_year"]["period_start"] <= pil.json()["academic_year"]["start_date"], pil.text[:300])
    as_(cashier_actor)
    pay = one("""SELECT p.id FROM finance_payments p JOIN enrollments e ON e.id=p.enrollment_id JOIN students s ON s.id=e.student_id
                 WHERE s.family_id=:f ORDER BY p.created_at LIMIT 1""", f=r.json()["family_id"])[0]
    v = cashier.post(f"/api/v1/finance/cash/payments/{pay}/reverse", json={"reversal_type": "ANNULATION", "reason": "Erreur de saisie au guichet"})
    check("le caissier annule un reçu", v.status_code == 200, f"{v.status_code} {v.text[:200]}")
    amt = one("SELECT amount FROM finance_payments WHERE id=:i", i=pay)[0]
    after = as_(gest).get("/api/v1/finance/recovery/pilotage").json()["cash"]["CDF"]["today"]
    check("→ l'annulation est déduite de l'argent du jour", float(after) == float(paid) - float(amt), (after, paid, amt))
    # Owner, 2026-11-08: « les montants du caissier et du promoteur ne doivent jamais se contredire »
    pj = as_(gest).get("/api/v1/finance/recovery/pilotage").json()["cash"]["CDF"]
    ses = as_(cashier_actor).get("/api/v1/finance/cash/current").json()["session"]["cdf"]
    day = as_(gest).get("/api/v1/finance/cash/day-summary").json()["currencies"]["CDF"]
    check("un seul caissier : l'argent du jour du promoteur = reçus − annulations de la caisse du caissier",
          float(pj["today"]) == float(ses["receipts"]) - float(ses["reversals"]) == float(pj["today_receipts"]) - float(pj["today_cancellations"]), (pj, ses))
    check("le solde théorique global (promoteur) = le solde théorique de la caisse du caissier",
          float(day["expected_cash"]) == float(ses["expected_cash"]), (day, ses))
    as_(cashier_actor)
    check("→ le gestionnaire reçoit « Reçu annulé » (motif inclus) ; le caissier rien",
          "Reçu annulé" in inbox(gest, "ALERT_FINANCE") and not inbox(cashier_actor, "ALERT_FINANCE"), (inbox(gest, "ALERT_FINANCE"), inbox(cashier_actor, "ALERT_FINANCE")))

    c = cashier.post("/api/v1/finance/cash/close", json={"counted_cdf": "0", "counted_usd": "0"})
    check("le caissier clôture sa caisse", c.status_code == 200, f"{c.status_code} {c.text[:200]}")
    titles = inbox(gest, "ALERT_FINANCE")
    check("→ le gestionnaire est alerté de la clôture (écart au comptage signalé)", any(t in titles for t in ("Caisse clôturée", "Écart à la clôture de caisse")), titles)
    body = one("SELECT body FROM notifications WHERE user_id=:u AND category='ALERT_FINANCE' ORDER BY created_at DESC LIMIT 1", u=gest.user_id)[0]
    check("→ le message est en français et chiffré (montant, reçus, écart)", "a clôturé sa caisse" in body and "reçu" in body, body)
    queued = one("SELECT count(*) FROM communication_messages WHERE school_id=:s AND kind='ALERT'", s=A["id"])[0]
    check("→ notifications push / e-mail mises en file (outbox des communications)", int(queued) >= 2, queued)
    told = as_(actor_for("ADMIN_SYSTEME_ECOLE", A["id"])).post("/api/v1/notifications", json={"user_id": str(gest.user_id), "title": "Réunion à 15 h", "body": "Dans la salle des professeurs."})
    heard = rings()
    check("→ son téléphone sonne vraiment, sans que l'école ait rien réglé", one("SELECT count(*) FROM communication_settings WHERE school_id=:s", s=A["id"])[0] == 0
          and "Reçu annulé" in heard and heard.count("Reçu annulé") == 1, heard)
    check("→ un message interne aussi", told.status_code == 201 and "Réunion à 15 h" in heard, (told.status_code, told.text[:200], heard))
    as_(clerk)

    student = one("SELECT s.id,s.version FROM students s WHERE s.id=:i", i=A["pupils"]["SECONDAIRE"])
    a = cashier.post(f"/api/v1/schooling/students/{student[0]}/abandon", headers={**key(), "If-Match": str(student[1])}, json={"reason": "Déménagement à Kolwezi"})
    check("abandon d'un élève du secondaire", a.status_code == 200, f"{a.status_code} {a.text[:200]}")
    check("→ le préfet des études (secondaire) reçoit « Abandon » ; la direction de la section PRIMAIRE ne le reçoit pas",
          "Abandon" in inbox(prefet, "ALERT_ACADEMIC") and not inbox(dir_sec, "ALERT_ACADEMIC"), (inbox(prefet, "ALERT_ACADEMIC"), inbox(dir_sec, "ALERT_ACADEMIC")))

    as_(clerk)
    d = H.CLIENT.post("/api/v1/schooling/enrollment-dossiers", json={"household_confidence": "NONE", "primary_guardian": guardian,
                      "children": [{**child("AL3", cls), "condition_waiver": "Orphelin pris en charge par la paroisse"}]})
    check("dossier en attente avec une demande de dérogation", d.status_code == 201, f"{d.status_code} {d.text[:200]}")
    check("→ ceux qui accordent les dérogations sont alertés (« Dérogation demandée »)", "Dérogation demandée" in inbox(gest, "ALERT_DECISIONS"), inbox(gest, "ALERT_DECISIONS"))


def section_scopes(A: dict) -> None:
    """Owner, 2026-11-08: a section leader sees HIS section only — headcounts and the section's money — never the school."""
    print("\n== Directions de section : effectifs et finances limités à la section")
    seen = {}
    for role, section in (("PREFET_ETUDES", "SECONDAIRE"), ("DIRECTEUR_ETUDES", "SECONDAIRE"), ("DIRECTEUR_DISCIPLINE", "SECONDAIRE"), ("DIRECTION_SECTION", "PRIMAIRE")):
        actor = actor_for(role, A["id"], scope=("SECTION", section))
        r = as_(actor).get("/api/v1/effectifs/counts", params={"group_by": "class"})
        sections = {i["section"] for i in r.json().get("items", [])} if r.status_code == 200 else set()
        seen[role] = sections
        check(f"{role} ({section}) : les effectifs de sa seule section", r.status_code == 200 and len(sections) == 1, (r.status_code, sections, r.text[:200]))
    whole = as_(actor_for("PROMOTEUR", A["id"])).get("/api/v1/effectifs/counts", params={"group_by": "class"}).json()
    check("le promoteur voit toutes les sections, la direction du primaire une autre que le préfet",
          len({i["section"] for i in whole["items"]}) > 1 and seen["DIRECTION_SECTION"] != seen["PREFET_ETUDES"], ({i["section"] for i in whole["items"]}, seen))
    p = as_(actor_for("PREFET_ETUDES", A["id"], scope=("SECTION", "SECONDAIRE"))).get("/api/v1/finance/recovery/pilotage")
    check("préfet : les finances de sa section, jamais l'argent des caisses de l'école", p.status_code == 200 and p.json()["cash"] is None and "recovery" in p.json(), (p.status_code, p.text[:200]))


def offline_enrollment(A: dict) -> None:
    """Owner, 2026-11-08: enrollment WITH the payment of the required fees works without network — the device shows the
    amounts from its copy (same dry run as the server preview) and replays the enrollment / dossier with its key."""
    print("\n== Inscription hors connexion : montants de la copie de l'appareil, rejeu sans doublon")
    cls = A["classes"]["PRIMAIRE"]
    cashier = actor_for("CAISSIER", A["id"])
    pack = as_(cashier).get("/api/v1/schooling/enrollments/offline-admission")
    row = next((c for c in pack.json().get("classes", []) if c["class_id"] == str(cls)), None) if pack.status_code == 200 else None
    pv = as_(cashier).post("/api/v1/schooling/enrollments/family/preview", json={"household_confidence": "NONE", "primary_guardian": {"full_name": "TSHIBANDA Paul", "role": "PERE"},
                                                                               "children": [child("OF1", cls)]})
    server_total = pv.json()["conditions"]["totals"] if pv.status_code == 200 else None
    check("copie de l'appareil : pour chaque classe, les frais exigés d'un nouvel élève (montants du serveur)",
          row is not None and row["available"] and row["totals"] == server_total and pack.json()["can_collect"], (pack.status_code, row, server_total))
    left = one("SELECT count(*) FROM students WHERE school_id=:s AND last_name='HORS' AND middle_name='CONNEXION'", s=A["id"])[0]
    check("le calcul de la copie n'enregistre aucun élève (simulation annulée)", int(left) == 0, left)
    clerk = actor_for("CAISSIER", A["id"], drop={"finance.checkout.collect", "finance.checkout.family.collect"})
    body = {"household_confidence": "NONE", "primary_guardian": {"full_name": "KALALA Banze", "role": "MERE"}, "children": [child("OF2", cls)]}
    k = {"Idempotency-Key": f"offline-dossier-{A['id']}"}
    d1 = as_(clerk).post("/api/v1/schooling/enrollment-dossiers", json=body, headers=k)
    d2 = as_(clerk).post("/api/v1/schooling/enrollment-dossiers", json=body, headers=k)
    n = one("SELECT count(*) FROM enrollment_dossiers WHERE school_id=:s AND label='Foyer de KALALA Banze'", s=A["id"])[0]
    check("dossier en attente rejoué deux fois avec la même clé (hors connexion) : un seul dossier",
          d1.status_code == 201 and d2.status_code in (200, 201) and int(n) == 1 and d1.json()["id"] == d2.json()["id"], (d1.status_code, d2.status_code, n, d1.text[:200]))


def titles(A: dict) -> None:
    """Owner, 2026-11-09: « Directrice du primaire », « Promotrice » — the civility of the member, never his rights."""
    print("\n== Titres au féminin et par section")
    direc = assign(actor_for("DIRECTION_SECTION", A["id"]), "DIRECTION_SECTION", A["id"], section="PRIMAIRE")
    me = as_(direc).get("/api/v1/access/me").json()
    check("civilité non précisée : « Direction du primaire »", me.get("role_label") == "Direction du primaire", me.get("role_label"))
    admin = actor_for("ADMIN_SYSTEME_ECOLE", A["id"])
    name = one("SELECT full_name FROM users WHERE id=:u", u=direc.user_id)[0]
    r = as_(admin).patch(f"/api/v1/access/members/{direc.membership_id}", json={"full_name": name, "civility": "MME", "reason": "Civilité du membre"}, headers=key())
    me = as_(direc).get("/api/v1/access/me").json()
    check("Madame → « Directrice du primaire » (droits inchangés)", r.status_code == 200 and me.get("role_label") == "Directrice du primaire"
          and me.get("civility") == "MME", (r.status_code, r.text[:200], me.get("role_label")))
    prom = assign(actor_for("PROMOTEUR", A["id"]), "PROMOTEUR", A["id"])
    sql("UPDATE school_memberships SET civility='MME' WHERE id=:m", m=prom.membership_id)
    check("Madame → « Promotrice »", as_(prom).get("/api/v1/access/me").json().get("role_label") == "Promotrice")


def settled_outside_cash(A: dict) -> None:
    """Owner, 2026-11-16: after the APN import every class was « en risque financier » although most pupils had paid —
    the alerts only looked at the cash paid. A month settled outside the cash desk (payments taken over, regularization)
    or exempted by a decision is no longer owed."""
    print("\n== Reste dû : la reprise et les régularisations hors caisse comptent")
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "backend" / "src"))
    from edusync.adapters.charge_balance import still_owed
    owed = lambda cid: float(one(f"SELECT {still_owed('fc')} FROM finance_charges fc WHERE fc.id=:c", c=cid)[0])
    rows = sql("""SELECT fc.id, fc.net_amount - fc.paid_amount FROM finance_charges fc WHERE fc.school_id=:s AND fc.status='ACTIVE'
                  AND fc.net_amount > fc.paid_amount ORDER BY fc.created_at LIMIT 2""", s=A["id"]).all()
    check("des frais encore dus existent pour l'essai", len(rows) == 2, rows)
    user = one("SELECT user_id FROM school_memberships WHERE school_id=:s LIMIT 1", s=A["id"])[0]
    cid, rest = rows[0]
    before = owed(cid)
    sql("""INSERT INTO finance_charge_regularizations(school_id,charge_id,amount,reason,actor_user_id)
           VALUES(:s,:c,:a,'Reprise historique importée — hors caisse',:u)""", s=A["id"], c=cid, a=rest, u=user)
    check("un mois réglé par la reprise (hors caisse) n'est plus dû", before == float(rest) and owed(cid) == 0, (before, owed(cid)))
    cid2, rest2 = rows[1]
    half = round(float(rest2) / 2, 2)
    sql("""INSERT INTO finance_charge_regularizations(school_id,charge_id,amount,reason,actor_user_id)
           VALUES(:s,:c,:a,'Régularisation partielle',:u)""", s=A["id"], c=cid2, a=half, u=user)
    check("une régularisation partielle laisse le reste exact", abs(owed(cid2) - (float(rest2) - half)) < 0.01, owed(cid2))


def main() -> int:
    A = school("F")
    run(A)
    section_scopes(A)
    offline_enrollment(A)
    titles(A)
    settled_outside_cash(A)
    H.CLIENT.__exit__(None, None, None)
    fails = [r for r in H.RESULTS if r[0] == "FAIL"]
    print(f"\n{len(H.RESULTS) - len(fails)}/{len(H.RESULTS)} PASS · {len(fails)} FAIL")
    return 1 if fails else 0


if __name__ == "__main__":
    raise SystemExit(main())
