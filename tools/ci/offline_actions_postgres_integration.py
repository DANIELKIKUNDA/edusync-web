"""Actions hors connexion — vraie HTTP + vraie PostgreSQL (propriétaire, 06/12/2026 : « 100 % offline, même les actions »).

L'appareil garde chaque action avec sa clé (Idempotency-Key) et la renvoie au retour du réseau — parfois DEUX fois quand la
première réponse s'est perdue en route. Ce passage renvoie deux fois, avec la même clé, les actions qui restaient en ligne :

* groupe 2 (en attente de validation) : décision financière, son annulation, report d'un frais, fin du report ;
* groupe 3 (préparées, exécutées au retour du réseau) : annulation d'un paiement, clôture de la journée de caisse.

Chaque action doit être appliquée UNE seule fois et renvoyer la même réponse ; une AUTRE clé garde les règles métier
(409 quand l'action est vraiment nouvelle et impossible). La clôture préparée hier soir et envoyée ce matin ferme la journée
où elle a été décidée (X-EduSync-Made-At).

    python tools/local/isolated_db.py env <db> -- ../.venv/Scripts/python.exe ../tools/ci/offline_actions_postgres_integration.py
"""
from __future__ import annotations

import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import three_roles_postgres_integration as H  # noqa: E402
from enrollment_deferral_postgres_integration import fixture  # noqa: E402
from three_roles_postgres_integration import actor_for, as_, check, key, one, school  # noqa: E402

REPLAY = {"X-EduSync-Replay": "outbox"}


def twice(actor, path: str, body: dict | None = None, extra: dict | None = None):
    k = {**key(), **(extra or {})}
    c = as_(actor)
    return c.post(path, json=body, headers=k), c.post(path, json=body, headers=k)


def count(q: str, **p) -> int:
    return int(one(q, **p)[0])


def run(A: dict) -> None:
    f = fixture(A)
    sid, enr = A["id"], str(f["enrollment"])
    caisse, gestion = actor_for("CAISSIER", sid), actor_for("GESTIONNAIRE", sid, extra={"finance.cash.day.close"})  # no standard role holds it: granted per school

    print("\n== Groupe 2 : décision financière rejouée")
    body = {"enrollment_id": enr, "decision_type": "EXEMPTION", "scope_type": "CHARGE", "charge_id": f["oct"], "value_type": "FIXED",
            "amount": "10000", "currency": "CDF", "reason": f"Réduction hors connexion {H.RUN}"}
    r1, r2 = twice(gestion, "/api/v1/finance/controls/decisions", body)
    n = count("SELECT count(*) FROM finance_decisions WHERE enrollment_id=:e", e=enr)
    check("décision envoyée deux fois avec la même clé : une seule décision, même réponse",
          r1.status_code == 200 and r2.status_code == 200 and r1.json().get("id") == r2.json().get("id") and n == 1, f"{r1.status_code}/{r2.status_code} {r1.text[:120]} n={n}")
    dec = r1.json().get("id")
    k = key()
    a = as_(gestion).post("/api/v1/finance/controls/decisions", json=body, headers=k)
    b = as_(gestion).post("/api/v1/finance/controls/decisions", json={**body, "amount": "50000"}, headers=k)
    check("même clé, autre montant → 409 (jamais une décision inventée)", a.status_code == 200 and b.status_code == 409, f"{a.status_code}/{b.status_code}")
    r = as_(caisse).post("/api/v1/finance/controls/decisions", json=body, headers=key())
    check("validation au retour : sans le droit, la décision est refusée avec sa raison (403)", r.status_code == 403, r.status_code)
    r1, r2 = twice(gestion, f"/api/v1/finance/controls/decisions/{dec}/cancel", {"reason": "Saisie en double"})
    n = count("SELECT count(*) FROM audit_events WHERE school_id=:s AND action='CANCEL_FINANCIAL_DECISION'", s=sid)
    check("annulation de décision rejouée : 200 deux fois, une seule annulation tracée", r1.status_code == 200 and r2.status_code == 200 and n == 1,
          f"{r1.status_code}/{r2.status_code} {r2.text[:120]} audit={n}")

    print("\n== Groupe 2 : report de juin rejoué")
    until = str(date.today() + timedelta(days=60))
    r1, r2 = twice(gestion, f"/api/v1/finance/controls/enrollments/{enr}/deferrals", {"charge_id": f["jun"], "until_date": until, "reason": "Paiera juin en février"})
    n = count("SELECT count(*) FROM finance_charge_deferrals WHERE charge_id=:c", c=f["jun"])
    check("report envoyé deux fois avec la même clé : un seul report (avant : 409 « déjà reporté »)",
          r1.status_code == 200 and r2.status_code == 200 and r1.json().get("id") == r2.json().get("id") and n == 1, f"{r1.status_code}/{r2.status_code} {r2.text[:120]} n={n}")
    dep = r1.json().get("id")
    r1, r2 = twice(gestion, f"/api/v1/finance/controls/deferrals/{dep}/end", {"reason": "La famille a apporté l'argent"})
    n = count("SELECT count(*) FROM audit_events WHERE school_id=:s AND action='END_ENROLLMENT_CHARGE_DEFERRAL'", s=sid)
    check("fin du report rejouée : 200 deux fois, une seule fin tracée", r1.status_code == 200 and r2.status_code == 200 and n == 1, f"{r1.status_code}/{r2.status_code} audit={n}")

    print("\n== Groupe 3 : annulation d'un paiement préparée hors connexion")
    o = as_(caisse).post("/api/v1/finance/cash/open", json={"opening_cdf": "0", "opening_usd": "0"}, headers=key())
    check("caisse ouverte", o.status_code in (200, 201), o.text[:150])
    p = as_(caisse).post("/api/v1/finance/checkout/collect", json={"enrollment_id": enr, "charge_ids": [f["jun"]], "amount": "60000", "currency": "CDF"}, headers=key())
    check("juin encaissé", p.status_code in (200, 201), f"{p.status_code} {p.text[:150]}")
    pay = one("SELECT id FROM finance_payments WHERE enrollment_id=:e ORDER BY created_at DESC LIMIT 1", e=enr)[0]
    rev = {"reversal_type": "ANNULATION", "reason": "Erreur de saisie au guichet"}
    r1, r2 = twice(caisse, f"/api/v1/finance/cash/payments/{pay}/reverse", rev, REPLAY)
    n = count("SELECT count(*) FROM finance_payment_reversals WHERE payment_id=:p", p=pay)
    check("annulation envoyée deux fois avec la même clé : une seule contre-opération, même réponse (avant : 409 au 2e envoi)",
          r1.status_code == 200 and r2.status_code == 200 and r1.json().get("id") == r2.json().get("id") and n == 1, f"{r1.status_code}/{r2.status_code} {r2.text[:150]} n={n}")
    r = as_(caisse).post(f"/api/v1/finance/cash/payments/{pay}/reverse", json=rev, headers=key())
    check("une AUTRE annulation du même reçu → 409 (règle inchangée)", r.status_code == 409, r.status_code)
    paid = float(one("SELECT paid_amount FROM finance_charges WHERE id=:i", i=f["jun"])[0])
    check("juin redevient payable une seule fois (payé = 0)", paid == 0, paid)

    print("\n== Groupe 3 : clôture de la journée préparée hors connexion")
    r = as_(gestion).post("/api/v1/finance/cash/day/close", headers={**key(), **REPLAY, "X-EduSync-Made-At": datetime.now(timezone.utc).isoformat()})
    check("caisse individuelle encore ouverte → refusé avec sa raison (409)", r.status_code == 409 and "individuelles" in r.text, f"{r.status_code} {r.text[:150]}")
    c = as_(caisse).post("/api/v1/finance/cash/close", json={"counted_cdf": "0", "counted_usd": "0"}, headers=key())
    check("caisse individuelle clôturée", c.status_code == 200, f"{c.status_code} {c.text[:150]}")
    made = {"X-EduSync-Made-At": datetime.now(timezone.utc).isoformat(), **REPLAY}
    r1, r2 = twice(gestion, "/api/v1/finance/cash/day/close", None, made)
    n = count("SELECT count(*) FROM audit_events WHERE school_id=:s AND action='CLOSE_CASH_DAY'", s=sid)
    snaps = count("SELECT count(*) FROM finance_cash_day_snapshots WHERE school_id=:s", s=sid)
    check("clôture envoyée deux fois avec la même clé : 200 deux fois, une seule clôture, un seul relevé par devise",
          r1.status_code == 200 and r2.status_code == 200 and r1.json() == r2.json() and n == 1 and snaps == len(r1.json().get("totals", [])),
          f"{r1.status_code}/{r2.status_code} {r2.text[:150]} audit={n} relevés={snaps}")
    check("la journée clôturée est celle où la clôture a été décidée", r1.json().get("day") == str(one("SELECT CURRENT_DATE")[0]), r1.json().get("day"))
    yesterday = {"X-EduSync-Made-At": (datetime.now(timezone.utc) - timedelta(days=1)).isoformat(), **REPLAY}
    r = as_(gestion).post("/api/v1/finance/cash/day/close", headers={**key(), **yesterday})
    check("clôture préparée HIER et envoyée aujourd'hui : c'est la journée d'hier qui est fermée (jamais aujourd'hui)",
          r.status_code == 200 and r.json().get("day") == str(one("SELECT CURRENT_DATE - 1")[0]), f"{r.status_code} {r.text[:150]}")


def main() -> int:
    A = school("A")
    run(A)
    H.CLIENT.__exit__(None, None, None)
    fails = [r for r in H.RESULTS if r[0] == "FAIL"]
    print(f"\n{len(H.RESULTS) - len(fails)}/{len(H.RESULTS)} PASS · {len(fails)} FAIL")
    return 1 if fails else 0


if __name__ == "__main__":
    raise SystemExit(main())
