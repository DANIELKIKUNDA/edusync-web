"""Abonnements EduSync (étape 1) — real HTTP + real PostgreSQL (owner, 2026-11-21).

Merged without activation: nothing changes for a school that has no subscription (APN). Checks:
1. a school without subscription reads « no subscription » and keeps working (no gating);
2. who may read / pay: Admin système and Gestionnaire by default, Promoteur reads only (each school may add the right);
3. a SIGNED provider message settles the invoice once: PAID, subscription ACTIVE, period extended;
4. replaying the same message changes nothing; an unsigned message is refused and writes nothing;
5. an amount mismatch is refused AND the rejection stays recorded;
6. the deadline pass: past the end → GRACE, past the grace → LIMITED, never touches school finance.

    python tools/local/isolated_db.py env <db> -- ../.venv/Scripts/python.exe ../tools/ci/saas_subscription_postgres_integration.py

CI=true, localhost only (three_roles_postgres_integration). Exits 1 on any FAIL.
"""
from __future__ import annotations

import json
import os
import sys
import uuid
from datetime import date, datetime, timedelta
from pathlib import Path

SECRET = "ci-only-webhook-secret-" + uuid.uuid4().hex          # random per run, never a real secret
os.environ["EDUSYNC_MOBILE_MONEY_WEBHOOK_SECRET"] = SECRET
sys.path.insert(0, str(Path(__file__).resolve().parent))
import three_roles_postgres_integration as H  # noqa: E402
from three_roles_postgres_integration import APP, CLIENT, RUN, actor_for, as_, check, one, school, sql  # noqa: E402
from edusync.adapters.postgres_subscription_lifecycle import run_once  # noqa: E402
from edusync.adapters.postgres_subscription_renewal import run_renewals  # noqa: E402
from edusync.adapters.mobile_money import sign_payload  # noqa: E402

WEBHOOK = "/api/v1/subscription-payments/webhooks/TESTPAY"


def hook(payload: dict, *, signed: bool = True):
    raw = json.dumps(payload).encode()
    headers = {"Content-Type": "application/json"}
    if signed:
        headers["X-EduSync-Signature"] = "sha256=" + sign_payload(SECRET, raw)
    return CLIENT.post(WEBHOOK, content=raw, headers=headers)


def subscription(A: dict, *, start: date, end: date, amount: str = "50.00"):
    plan, ver, sub, inv, pay = (uuid.uuid4() for _ in range(5))
    sql("INSERT INTO saas_plans(id,code,name,status) VALUES(:i,:c,'Finances','ACTIVE')", i=plan, c=f"FIN-{RUN}-{plan.hex[:6]}")
    sql("""INSERT INTO saas_plan_versions(id,plan_id,version,billing_cycle,currency,amount,grace_days,effective_from,status)
           VALUES(:i,:p,1,'MONTHLY','USD',:a,10,:f,'PUBLISHED')""", i=ver, p=plan, a=amount, f=start)
    sql("""INSERT INTO saas_subscriptions(id,school_id,plan_version_id,billing_cycle,status,current_period_start,current_period_end,grace_days)
           VALUES(:i,:s,:v,'MONTHLY','PENDING_PAYMENT',:a,:b,10)""", i=sub, s=A["id"], v=ver, a=start, b=end)
    sql("""INSERT INTO saas_invoices(id,invoice_number,school_id,subscription_id,status,currency,period_start,period_end,issued_at,due_at,subtotal,total)
           VALUES(:i,:n,:s,:sub,'ISSUED','USD',:a,:b,now(),now()+interval '7 days',:t,:t)""",
        i=inv, n=f"VT-{RUN}-{inv.hex[:6]}", s=A["id"], sub=sub, a=start, b=end + timedelta(days=30), t=amount)
    ref = f"PRV-{inv.hex[:10]}"
    sql("""INSERT INTO saas_payments(id,payment_reference,invoice_id,school_id,provider,provider_reference,channel,status,currency,amount)
           VALUES(:i,:r,:inv,:s,'TESTPAY',:pr,'MOBILE_MONEY','PENDING','USD',:a)""",
        i=pay, r=f"PAY-{pay.hex[:12]}", inv=inv, s=A["id"], pr=ref, a=amount)
    return sub, inv, pay, ref


def run(A: dict, B: dict) -> None:
    print("\n== Abonnements EduSync — étape 1 sans activation (21/11/2026)")
    admin, gest, promo = (actor_for(r, A["id"]) for r in ("ADMIN_SYSTEME_ECOLE", "GESTIONNAIRE", "PROMOTEUR"))
    r = as_(admin).get("/api/v1/subscription/account")
    check("école sans abonnement : « aucun abonnement », aucune erreur", r.status_code == 200 and r.json().get("subscription") is None, r.text[:200])
    r = as_(gest).get("/api/v1/schooling/families")      # a role that holds families.read
    check("école sans abonnement : le travail continue (aucun blocage)", r.status_code == 200, r.status_code)
    check("le promoteur peut consulter l'abonnement", as_(promo).get("/api/v1/subscription/account").status_code == 200)
    check("par défaut, le promoteur ne paie pas (règle lecture seule ; l'école peut ajouter ce droit)",
          "subscription.payment.create" not in promo.permissions and "subscription.payment.create" in gest.permissions
          and "subscription.payment.create" in admin.permissions)
    adj = one("SELECT school_adjustable FROM capability_catalog WHERE code='subscription.payment.create'")
    check("droit de payer ajustable par chaque école", bool(adj and adj[0]), adj)

    nav = lambda actor: [n["key"] for n in as_(actor).get("/api/v1/access/me").json().get("navigation", [])]  # noqa: E731
    check("école SANS abonnement : aucun menu « Mon abonnement » (contrat direct, APN)", "subscription" not in nav(admin), nav(admin))
    today = date.today()
    sub, inv, pay, ref = subscription(A, start=today - timedelta(days=5), end=today + timedelta(days=25))
    check("école AVEC abonnement : le menu « Mon abonnement » apparaît, en fin de menu",
          "subscription" in nav(admin) and nav(admin).index("subscription") > 1, nav(admin))
    before_fin = one("SELECT count(*) FROM finance_payments WHERE school_id=:s", s=A["id"])[0]
    r = hook({"event_id": f"EVT-{RUN}-1", "provider_reference": ref, "status": "SUCCEEDED", "amount": "50.00", "currency": "USD"}, signed=False)
    check("message NON signé → refusé, rien d'écrit", r.status_code == 401 and one(
        "SELECT count(*) FROM saas_payment_webhooks WHERE provider_event_id=:e", e=f"EVT-{RUN}-1")[0] == 0, r.status_code)
    ok = {"event_id": f"EVT-{RUN}-2", "provider_reference": ref, "status": "SUCCEEDED", "amount": "50.00", "currency": "USD"}
    r = hook(ok)
    st = one("SELECT i.status, i.paid_total, s.status FROM saas_invoices i JOIN saas_subscriptions s ON s.id=i.subscription_id WHERE i.id=:i", i=inv)
    check("message signé : facture PAYÉE, abonnement ACTIF", r.status_code == 200 and st[0] == "PAID" and float(st[1]) == 50 and st[2] == "ACTIVE",
          (r.status_code, r.text[:200], st))
    r = hook(ok)
    check("le même message rejoué ne change rien", r.status_code == 200 and r.json().get("replayed") is True
          and float(one("SELECT paid_total FROM saas_invoices WHERE id=:i", i=inv)[0]) == 50, r.text[:200])
    r = hook({**ok, "event_id": f"EVT-{RUN}-3"})
    check("même paiement sous un autre identifiant : compté une seule fois", r.status_code == 200
          and float(one("SELECT paid_total FROM saas_invoices WHERE id=:i", i=inv)[0]) == 50, r.text[:200])
    check("la caisse de l'école n'est pas touchée", one("SELECT count(*) FROM finance_payments WHERE school_id=:s", s=A["id"])[0] == before_fin)

    _, inv2, _, ref2 = subscription(B, start=today - timedelta(days=5), end=today + timedelta(days=25), amount="80.00")
    r = hook({"event_id": f"EVT-{RUN}-4", "provider_reference": ref2, "status": "SUCCEEDED", "amount": "1.00", "currency": "USD"})
    rej = one("SELECT processing_status, error_code FROM saas_payment_webhooks WHERE provider_event_id=:e", e=f"EVT-{RUN}-4")
    check("montant différent → refusé, et le refus reste enregistré", r.status_code == 409 and rej is not None
          and tuple(rej) == ("REJECTED", "PAYMENT_MISMATCH") and one("SELECT status FROM saas_invoices WHERE id=:i", i=inv2)[0] == "ISSUED",
          (r.status_code, rej))

    # The school asks to pay by Mobile Money (closed by default; the sandbox sends nothing outside).
    pay_url = lambda i: f"/api/v1/subscription/invoices/{i}/mobile-money"  # noqa: E731
    ask = lambda actor, i, amount, key: as_(actor).post(pay_url(i), json={"phone": "0812345678", "amount": amount}, headers={"Idempotency-Key": f"{RUN}-{key}"})  # noqa: E731
    gest_b, settings = actor_for("GESTIONNAIRE", B["id"]), APP.state.services.settings
    written = lambda: one("SELECT count(*) FROM saas_payments WHERE invoice_id=:i AND payment_reference LIKE 'MOB-%'", i=inv2)[0]  # noqa: E731
    r = ask(gest_b, inv2, "80.00", "closed")
    check("Mobile Money fermé → refus clair, rien d'écrit", r.status_code == 503 and "pas encore activé" in r.text and written() == 0, (r.status_code, r.text[:200]))
    before_mode = settings.mobile_money_mode
    object.__setattr__(settings, "mobile_money_mode", "sandbox")
    try:
        r = ask(gest_b, inv2, "80.01", "more")
        check("montant au-dessus du solde → 409", r.status_code == 409 and "dépasse le solde de 80.00 USD" in r.text, (r.status_code, r.text[:200]))
        r = ask(gest, inv2, "80.00", "other")
        check("facture d'une autre école → introuvable", r.status_code == 404 and written() == 0, (r.status_code, r.text[:200]))
        r = ask(gest_b, inv2, "80.00", "ok")
        kept = one("SELECT status, payer_phone_masked, provider_reference FROM saas_payments WHERE id=:i", i=r.json().get("id"))
        check("demande envoyée : en attente, numéro masqué", r.status_code == 202 and kept is not None and kept[0] == "PENDING"
              and kept[1] == "+243•••••678" and kept[2].startswith("SANDBOX-"), (r.status_code, r.text[:200], kept))
        again = ask(gest_b, inv2, "80.00", "ok")
        check("la même demande rejouée ne crée pas un second paiement", again.status_code == 202 and again.json() == r.json() and written() == 1, again.text[:200])
        check("la facture reste impayée tant que l'opérateur n'a pas confirmé", one("SELECT status FROM saas_invoices WHERE id=:i", i=inv2)[0] == "ISSUED")
    finally:
        object.__setattr__(settings, "mobile_money_mode", before_mode)

    sql("UPDATE saas_subscriptions SET status='ACTIVE', current_period_start=:a, current_period_end=:b WHERE id=:i",
        a=today - timedelta(days=40), b=today - timedelta(days=3), i=sub)
    run_once(APP.state.services, today=today)
    check("échéance dépassée de 3 jours → GRÂCE", one("SELECT status FROM saas_subscriptions WHERE id=:i", i=sub)[0] == "GRACE")
    run_once(APP.state.services, today=today + timedelta(days=10))
    check("grâce dépassée → LIMITÉ (sans aucun blocage tant que l'étape 2 n'est pas décidée)",
          one("SELECT status FROM saas_subscriptions WHERE id=:i", i=sub)[0] == "LIMITED"
          and as_(gest).get("/api/v1/schooling/families").status_code == 200)
    check("aucun module de cet abonnement ne se ferme, ni maintenant ni plus tard", one("""SELECT count(*) FROM saas_entitlements
        WHERE subscription_id=:i AND (status<>'ACTIVE' OR ends_at IS NOT NULL)""", i=sub)[0] == 0)


def by_itself(A: dict, B: dict) -> None:
    """Owner, 2027-01-02: EduSync issues its invoices and reminds the school alone. A month of its life, hour by hour where it matters."""
    print("\n== Factures et rappels automatiques (02/01/2027)")
    services, start = APP.state.services, date.today() + timedelta(days=3)
    gest = actor_for("GESTIONNAIRE", A["id"])
    sql("""INSERT INTO rbac_assignments(id,user_id,membership_id,role_id,school_id,active,valid_from)
        SELECT gen_random_uuid(),:u,:m,id,:s,true,now()-interval '1 day' FROM rbac_roles WHERE code='GESTIONNAIRE' AND school_id IS NULL""", u=gest.user_id, m=gest.membership_id, s=A["id"])
    sub, inv, *_ = subscription(A, start=start - timedelta(days=30), end=start)
    sql("UPDATE saas_invoices SET period_end=:e, status='PAID', paid_total=total WHERE id=:i", e=start, i=inv)
    sql("UPDATE saas_subscriptions SET status='ACTIVE' WHERE id=:i", i=sub)
    at = lambda d, h=9: datetime(d.year, d.month, d.day, h)
    invoices = lambda: one("SELECT count(*), max(total), max(due_at)::date, max(id::text) FROM saas_invoices WHERE subscription_id=:s AND id<>:i", s=sub, i=inv)
    told = lambda: one("SELECT count(*) FROM notifications WHERE school_id=:s AND category='ABONNEMENT'", s=A["id"])[0]
    steps = lambda: one("SELECT string_agg(step, ',' ORDER BY sent_at, step) FROM saas_invoice_reminders r JOIN saas_invoices i ON i.id=r.invoice_id WHERE i.subscription_id=:s", s=sub)[0]
    run_renewals(services, now=at(date.today() - timedelta(days=5)))
    check("plus de 7 jours avant : aucune facture", invoices()[0] == 0, invoices())
    run_renewals(services, now=at(date.today(), 22))
    n = invoices()
    check("7 jours avant : la facture du mois suivant, au prix de l'offre", n[0] == 1 and float(n[1]) == 50 and n[2] >= start, n)
    check("la nuit, aucun téléphone ne sonne", told() == 0, told())
    for hour in (9, 9, 12):
        run_renewals(services, now=at(date.today(), hour))
    first = told()
    check("le matin : l'école est prévenue, une seule fois", first >= 1 and invoices()[0] == 1 and steps() == "ISSUED", (first, steps()))
    check("un téléphone et un e-mail sont demandés avec la boîte de réception", one("""SELECT count(*) FROM communication_messages
        WHERE school_id=:s AND idempotency_key LIKE 'alert:saas:%'""", s=A["id"])[0] == 1)
    due = n[2]
    run_renewals(services, now=at(due))
    run_renewals(services, now=at(due + timedelta(days=3)))
    check("le jour même, puis 3 jours de retard : deux rappels de plus", steps() == "ISSUED,DUE,LATE_3" and told() == 3 * first, (steps(), told(), first))
    body = one("SELECT body FROM notifications WHERE school_id=:s AND category='ABONNEMENT' ORDER BY created_at DESC LIMIT 1", s=A["id"])[0]
    check("le message nomme l'école, le montant et le retard", "50 $" in body and "il y a 3 jours" in body, body)
    boss = actor_for("PROMOTEUR", A["id"]).user_id
    sql("INSERT INTO rbac_assignments(user_id,role_id,active,reason) SELECT :u,id,true,'essai' FROM rbac_roles WHERE code='MANAGER_SYSTEME' AND school_id IS NULL", u=boss)
    run_renewals(services, now=at(due + timedelta(days=7)))
    check("en retard : le manager d'EduSync est averti aussi, une seule fois", one("SELECT count(*) FROM notifications WHERE user_id=:u AND school_id IS NULL AND title LIKE 'Facture en retard : %' AND body LIKE '%' || :n || '%'",
          u=boss, n=one("SELECT invoice_number FROM saas_invoices WHERE id=CAST(:i AS uuid)", i=n[3])[0])[0] == 1)
    sql("UPDATE rbac_assignments SET active=false WHERE user_id=:u", u=boss)
    check("l'autre école ne reçoit rien", one("SELECT count(*) FROM notifications WHERE school_id=:s AND category='ABONNEMENT'", s=B["id"])[0] == 0)
    account = as_(gest).get("/api/v1/subscription/account").json()
    check("l'école voit sa facture dans « Mon abonnement »", any(i["id"] == n[3] for i in account["invoices"]), [i["id"] for i in account["invoices"]])
    sql("UPDATE saas_invoices SET status='PAID', paid_total=total WHERE id=:i", i=n[3])
    run_renewals(services, now=at(due + timedelta(days=15)))
    check("payée : plus aucun rappel", steps() == "ISSUED,DUE,LATE_3,LATE_7", steps())
    sql("UPDATE saas_subscriptions SET auto_renew=false WHERE id=:i", i=sub)
    run_renewals(services, now=at(due + timedelta(days=60)))
    check("renouvellement manuel : EduSync ne facture plus seul", invoices()[0] == 1, invoices())
    check("aucun module ne se ferme", one("SELECT count(*) FROM saas_entitlements WHERE subscription_id=:i AND status<>'ACTIVE'", i=sub)[0] == 0)
    check("la caisse de l'école n'est pas touchée", one("SELECT count(*) FROM finance_payments WHERE school_id=:s", s=A["id"])[0] == 0)


def main() -> int:
    A, B = school("A"), school("B")
    run(A, B)
    by_itself(school("C"), B)
    H.CLIENT.__exit__(None, None, None)
    fails = [r for r in H.RESULTS if r[0] == "FAIL"]
    print(f"\n{len(H.RESULTS) - len(fails)}/{len(H.RESULTS)} PASS · {len(fails)} FAIL")
    return 1 if fails else 0


if __name__ == "__main__":
    raise SystemExit(main())
