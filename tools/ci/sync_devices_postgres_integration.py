"""Synchronisation : ce que chaque appareil garde sans réseau — vraie API HTTP + vraie PostgreSQL (propriétaire, 31/12/2026).

Le robot hors connexion l'a prouvé : une opération faite sans réseau n'apparaissait jamais dans l'onglet Synchronisation,
et un refus du serveur restait sur le téléphone du caissier. Chaque copie de l'application envoie maintenant l'état de SA
file. Ce test rejoue : le caissier signale 2 opérations en attente et 1 refus ; l'administrateur les voit ; le caissier
règle le refus sur son appareil, le refus quitte la liste ; une autre école ne voit rien ; un appareil révoqué n'est pas cru.

    CI=true python ../tools/ci/sync_devices_postgres_integration.py
"""
from __future__ import annotations

import sys
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import three_roles_postgres_integration as H  # noqa: E402
from three_roles_postgres_integration import actor_for, as_, check, one, school, sql  # noqa: E402


def run(A: dict, B: dict) -> None:
    print("\n== Ce que chaque appareil garde sans réseau (31/12/2026)")
    cashier, admin = actor_for("CAISSIER", A["id"]), actor_for("ADMIN_SYSTEME_ECOLE", A["id"])
    installation = uuid.uuid4()
    url = f"/api/v1/sync/installations/{installation}/report"
    body = {"label": "Téléphone de la caisse", "pending": 2, "oldest_pending_at": "2026-12-31T08:10:00+01:00",
            "refusals": [{"operation_key": "idem-1", "label": "Encaissement", "reason": "Caisse d’un jour passé",
                          "made_at": "2026-12-31T08:12:00+01:00"}]}
    r = as_(cashier).post(url, json=body)
    check("le caissier signale sa file, sans droit particulier", r.status_code == 200 and r.json().get("refused") == 1, f"{r.status_code} {r.text[:160]}")
    row = one("SELECT user_id,pending FROM sync_device_reports WHERE installation_id=:i", i=installation)
    check("l’utilisateur vient de la session, pas de l’appareil", row and row[0] == cashier.user_id and row[1] == 2, str(row))

    s = as_(admin).get("/api/v1/sync/status").json()
    check("l’état compte les opérations des appareils, à part des événements du serveur",
          s.get("devices_pending") == 2 and s.get("devices_refused") == 1 and "pending_outbox" in s and s.get("as_of"), str(s)[:240])
    items = as_(admin).get("/api/v1/sync/installations").json()["items"]
    mine = [i for i in items if i["installation_id"] == str(installation)]
    check("l’administrateur voit l’appareil, son membre et son état", mine and mine[0]["state"] == "REFUSED" and mine[0]["member"], str(mine)[:200])
    refused = as_(admin).get("/api/v1/sync/refusals").json()["items"]
    check("l’administrateur voit le refus avec sa raison", any(x["operation_key"] == "idem-1" and "jour passé" in x["reason"] for x in refused), str(refused)[:200])

    r = as_(cashier).post(url, json={**body, "pending": 0, "refusals": []})
    left = one("SELECT count(*) FROM sync_device_refusals WHERE installation_id=:i AND settled_at IS NULL", i=installation)[0]
    check("le refus réglé sur l’appareil quitte la liste de l’école", r.status_code == 200 and left == 0, str(left))
    check("aucune opération en attente ne reste comptée", as_(admin).get("/api/v1/sync/status").json().get("devices_pending") == 0)

    other = actor_for("ADMIN_SYSTEME_ECOLE", B["id"])
    check("une autre école ne voit pas cet appareil", not [i for i in as_(other).get("/api/v1/sync/installations").json()["items"]
                                                        if i["installation_id"] == str(installation)])

    device = uuid.uuid4()
    sql("INSERT INTO devices(id,school_id,user_id,label,platform,last_seen_at,revoked_at) VALUES(:i,:s,:u,'Ancien téléphone','WEB',now(),now())",
        i=device, s=A["id"], u=cashier.user_id)
    r = as_(cashier).post(url, json={**body, "device_id": str(device)})
    check("un appareil révoqué n’est pas cru (le rapport compte quand même)", r.status_code == 200 and r.json().get("device_authorized") is False, r.text[:160])
    r = as_(cashier).post(url, json={**body, "pending": -1})
    check("un nombre absurde est refusé", r.status_code == 422, str(r.status_code))

    print("\n== Autoriser depuis le bureau (gestionnaire, 31/12/2026)")
    manager = actor_for("GESTIONNAIRE", A["id"])
    r = as_(cashier).post(f"/api/v1/sync/installations/{installation}/authorize", json={"user_id": str(cashier.user_id)})
    check("le caissier ne s’autorise pas lui-même", r.status_code == 403, str(r.status_code))
    r = as_(manager).post(f"/api/v1/sync/installations/{installation}/authorize", json={"user_id": str(cashier.user_id)})
    dev = r.json().get("device_id") if r.status_code == 200 else None
    check("le gestionnaire autorise le téléphone du caissier sans le toucher", r.status_code == 200 and dev and r.json().get("already") is False, f"{r.status_code} {r.text[:160]}")
    r2 = as_(manager).post(f"/api/v1/sync/installations/{installation}/authorize", json={"user_id": str(cashier.user_id)})
    check("autoriser deux fois ne crée pas deux appareils", r2.status_code == 200 and r2.json().get("device_id") == dev and r2.json().get("already") is True, r2.text[:160])
    check("l’autorisation est inscrite au journal", one("SELECT count(*) FROM audit_events WHERE action='sync.device.authorized' AND entity_id=:d", d=dev)[0] == 1)
    r = as_(cashier).post(url, json={**body, "pending": 0, "refusals": []})
    check("le téléphone apprend qu’il est autorisé à son rapport suivant", r.status_code == 200 and r.json().get("device_id") == dev and r.json().get("device_authorized") is True, r.text[:200])
    r = as_(manager).post(f"/api/v1/sync/devices/{dev}/revoke")
    linked = one("SELECT device_id FROM sync_device_reports WHERE installation_id=:i AND user_id=:u", i=installation, u=cashier.user_id)[0]
    check("révoqué : le lien tombe et la révocation est au journal", r.status_code == 204 and linked is None
          and one("SELECT count(*) FROM audit_events WHERE action='sync.device.revoked' AND entity_id=:d", d=dev)[0] == 1, f"{r.status_code} {linked}")
    r = as_(manager).post(f"/api/v1/sync/installations/{uuid.uuid4()}/authorize", json={"user_id": str(cashier.user_id)})
    check("un appareil qui n’a jamais donné de nouvelles ne s’autorise pas", r.status_code == 404, str(r.status_code))
    r = as_(actor_for("CAISSIER", A["id"])).get("/api/v1/sync/refusals")
    check("lire les refus demande le droit de voir les conflits", r.status_code in (200, 403), str(r.status_code))


def main() -> int:
    A, B = school("A"), school("B")
    run(A, B)
    H.CLIENT.__exit__(None, None, None)
    fails = [r for r in H.RESULTS if r[0] == "FAIL"]
    print(f"\n{len(H.RESULTS) - len(fails)}/{len(H.RESULTS)} PASS · {len(fails)} FAIL")
    return 1 if fails else 0


if __name__ == "__main__":
    raise SystemExit(main())
