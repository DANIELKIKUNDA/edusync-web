"""Cartes par type de frais — vraie API HTTP + vraie PostgreSQL (propriétaire, 29/11/2026, EXCELLENCIA COLLEGE RIZIKI).

« Reste à recouvrer » (tableau de bord) et « Entrées du jour » (caisse) ne doivent pas rester globaux : minerval, frais de
pratique, frais connexes séparés. Les lignes doivent tomber EXACTEMENT sur le montant de la carte.

    python tools/local/isolated_db.py env <db> -- ../.venv/Scripts/python.exe ../tools/ci/dashboard_by_fee_postgres_integration.py
"""
from __future__ import annotations

import sys
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import three_roles_postgres_integration as H  # noqa: E402
from three_roles_postgres_integration import actor_for, as_, check, key, one, school  # noqa: E402
from linked_month_fees_postgres_integration import fixture  # noqa: E402
from alerts_postgres_integration import assign  # noqa: E402


def run(A: dict) -> None:
    print("\n== Cartes par type de frais : reste à recouvrer, entrées du jour (29/11/2026)")
    f = fixture(A)                                   # minerval 63 000 + frais de pratique 20 000, septembre et octobre
    caisse = actor_for("CAISSIER", A["id"])
    c = as_(caisse)
    o = c.post("/api/v1/finance/cash/open", json={"opening_cdf": "0", "opening_usd": "0"}, headers=key())
    check("caisse ouverte", o.status_code in (200, 201), o.text[:150])
    r = c.post("/api/v1/finance/checkout/collect", json={"enrollment_id": str(f["enrollment"]), "charge_ids": [f["m_sep"], f["p_sep"]],
                                                         "amount": "41500", "currency": "CDF"}, headers=key())
    check("41 500 encaissés pour septembre", r.status_code in (200, 201), r.text[:150])
    session = c.get("/api/v1/finance/cash/current").json()["session"]
    split = {x["fee"]: Decimal(x["amount"]) for x in c.get(f"/api/v1/finance/cash/{session['id']}/by-fee").json()["items"]}
    check("entrées du jour : Minerval 31 500 et Frais de pratique 10 000", split == {"Minerval": Decimal("31500"), "Frais de pratique": Decimal("10000")}, str(split))
    check("entrées du jour : la répartition tombe sur le total de la carte", sum(split.values()) == Decimal(session["cdf"]["receipts"]),
          f"{sum(split.values())} vs {session['cdf']['receipts']}")
    autre = as_(actor_for("CAISSIER", A["id"]))
    r = autre.get(f"/api/v1/finance/cash/{session['id']}/by-fee")
    check("la caisse d'un autre caissier reste privée (403)", r.status_code == 403, f"{r.status_code}")
    g = as_(actor_for("GESTIONNAIRE", A["id"], extra={"finance.recovery.monthly.read"}))
    p = g.get("/api/v1/finance/recovery/pilotage")
    check("tableau de bord lisible", p.status_code == 200, p.text[:150])
    rec = p.json()["recovery"]["CDF"] if p.status_code == 200 else {}
    rows = {x["fee"]: x for x in rec.get("by_fee", [])}
    check("reste à recouvrer : Minerval 94 500 et Frais de pratique 30 000", set(rows) == {"Minerval", "Frais de pratique"}
          and Decimal(rows["Minerval"]["remaining"]) == 94500 and Decimal(rows["Frais de pratique"]["remaining"]) == 30000, str(rows)[:300])
    check("reste à recouvrer : les lignes tombent sur le total de la carte", sum(Decimal(x["remaining"]) for x in rows.values()) == Decimal(rec.get("remaining", "-1")),
          f"{rec.get('remaining')}")
    check("reste à recouvrer : « déjà échu » ≤ reste, et un élève compté", all(Decimal(x["overdue"] or 0) <= Decimal(x["remaining"]) and x["debtors"] == 1 for x in rows.values()),
          str(rows)[:300])
    # « Qui n'a pas payé ? » en un clic : « Septembre » du graphique → ses élèves, tous les frais du mois (sans choisir le frais)
    r = g.get("/api/v1/finance/recovery/direction-report", params={"period_order": 1, "currency": "CDF"})
    body = r.json() if r.status_code == 200 else {}
    unpaid = body.get("unpaid", [])
    check("septembre sans choisir le frais : la liste s'ouvre (plus d'erreur 422)", r.status_code == 200, f"{r.status_code} {r.text[:160]}")
    check("septembre : l'élève non en ordre est listé, avec son reste (minerval + pratique)", len(unpaid) == 1
          and Decimal(str(unpaid[0].get("remaining", unpaid[0].get("unpaid", 0)))) == Decimal("41500"), str(unpaid)[:300])
    check("septembre : le titre nomme le mois", "Septembre" in str(body.get("title", "")), str(body.get("title")))
    # Badge « Impayés » de la barre du bas (30/11/2026) : exactement le nombre d'élèves de la liste du jour
    full = g.get("/api/v1/finance/recovery/direction-report", params={"currency": "CDF"})
    badge = g.get("/api/v1/finance/recovery/unpaid-summary")
    n_list = len(full.json().get("unpaid", [])) if full.status_code == 200 else -1
    check("badge Impayés = nombre d'élèves de la liste « Qui n'a pas payé ? »", badge.status_code == 200 and badge.json().get("not_in_order") == n_list == 1,
          f"{badge.status_code} {badge.text[:120]} liste={n_list}")
    # « Quand l'enfant a-t-il payé septembre ? » (30/11/2026) : chaque mois porte la date et le reçu de son paiement
    receipt = one("SELECT p.receipt_number FROM finance_payments p WHERE p.enrollment_id=:e ORDER BY p.created_at DESC LIMIT 1", e=f["enrollment"])[0]
    day = one("SELECT CAST(s.business_date AS text) FROM finance_payments p JOIN finance_cash_sessions s ON s.id=p.cash_session_id WHERE p.enrollment_id=:e LIMIT 1", e=f["enrollment"])[0]
    acc = g.get(f"/api/v1/finance/reports/students/{A['pupils']['SECONDAIRE']}/account")
    charges = {c["id"]: c for c in acc.json().get("charges", [])} if acc.status_code == 200 else {}
    sep = charges.get(str(f["m_sep"]), {}).get("settlements", [])
    check("fiche élève : septembre (minerval) montre la date et le reçu du paiement", len(sep) == 1 and sep[0]["date"] == day
          and sep[0]["proof"] == receipt and sep[0]["kind"] == "CAISSE" and float(sep[0]["amount"]) == 31500 and not sep[0]["cancelled"], str(sep)[:200])
    check("fiche élève : octobre, pas encore payé, n'a aucun paiement", charges.get(str(f["m_oct"]), {}).get("settlements") == [], str(charges.get(str(f["m_oct"])))[:150])
    # Alerte de clôture (30/11/2026) : les responsables (promoteur, gestionnaire, chargé des finances) lisent la répartition par frais
    gest = assign(actor_for("GESTIONNAIRE", A["id"]), "GESTIONNAIRE", A["id"])   # a real role assignment: alerts read it
    closed = as_(caisse).post("/api/v1/finance/cash/close", json={"counted_cdf": "41500", "counted_usd": "0"})
    check("la caissière clôture sa caisse", closed.status_code == 200, f"{closed.status_code} {closed.text[:160]}")
    body = one("SELECT body FROM notifications WHERE user_id=:u AND category='ALERT_FINANCE' ORDER BY created_at DESC LIMIT 1", u=gest.user_id)
    check("alerte de clôture au gestionnaire : « Dont Minerval 31 500 FC, Frais de pratique 10 000 FC »", body is not None
          and "Dont Minerval 31 500 FC" in body[0] and "Frais de pratique 10 000 FC" in body[0], str(body)[:300])
    r = as_(actor_for("ENSEIGNANT", A["id"])).get("/api/v1/finance/recovery/unpaid-summary")
    check("badge refusé à qui ne suit pas le recouvrement (403)", r.status_code == 403, f"{r.status_code}")


def main() -> int:
    A = school("A")
    run(A)
    H.CLIENT.__exit__(None, None, None)
    fails = [r for r in H.RESULTS if r[0] == "FAIL"]
    print(f"\n{len(H.RESULTS) - len(fails)}/{len(H.RESULTS)} PASS · {len(fails)} FAIL")
    return 1 if fails else 0


if __name__ == "__main__":
    raise SystemExit(main())
