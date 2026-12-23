"""Agent finance — real HTTP + real PostgreSQL (owner, 2026-12-23).

One line per family with every child; a fee put off, a salary deduction or a followed plan leaves the family alone; the
answer (promise, unreachable, dispute) moves the family; a promise that passes without payment brings it back first, never
when money came in; one answer per key, also on replay; scopes, rights, another school; an answer is never changed; no money
moves; « À faire aujourd'hui » shows each person only what his rights open.

    python tools/local/isolated_db.py env <db> -- ../.venv/Scripts/python.exe ../tools/ci/finance_agent_postgres_integration.py
"""
from __future__ import annotations

import sys
import uuid
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parent))
import direction_report_postgres_integration as D  # noqa: E402
import three_roles_postgres_integration as H  # noqa: E402
from three_roles_postgres_integration import RUN, actor_for, as_, check, key, one, school, sql  # noqa: E402

BASE = "/api/v1/finance/agent"
NOW = datetime.now(ZoneInfo("Africa/Lubumbashi"))
TODAY = NOW.date()
OUTBOX = lambda at: {"X-EduSync-Replay": "outbox", "X-EduSync-Made-At": at.isoformat()}   # noqa: E731


def fixture(A: dict) -> dict:
    fee = uuid.uuid4(); A["fee"], A["sched"] = fee, {}
    sql("INSERT INTO fee_types(id,school_id,code,label,periodicity,default_currency,regulatory,enabled) VALUES(:i,:s,'SCOLARITE','Minerval','MONTHLY','CDF',false,true)", i=fee, s=A["id"])
    for sec in ("PRIMAIRE", "SECONDAIRE"):
        for code, label, order, due in (("09", "Septembre", 1, "2026-09-30"), ("10", "Octobre", 2, "2026-10-31")):
            A["sched"][sec, code] = uuid.uuid4()
            sql("""INSERT INTO fee_schedules(id,school_id,academic_year_id,class_id,fee_type_id,period_code,period_label,period_order,due_date,amount,currency)
                   VALUES(:i,:s,:y,:c,:f,:p,:l,:o,:d,20000,'CDF')""", i=A["sched"][sec, code], s=A["id"], y=A["year"], c=A["classes"][sec], f=fee, p=code, l=label, o=order, d=due)
    P = {}
    for name, sec, months in (("LONG", "SECONDAIRE", ("09", "10")), ("MOIS", "SECONDAIRE", ("10",)), ("REPORT", "SECONDAIRE", ("10",)), ("PLAN", "SECONDAIRE", ("10",)),
                              ("SALAIRE", "SECONDAIRE", ("10",)), ("PETIT", "PRIMAIRE", ("10",))):
        st, enr = D.pupil(A, sec, name, "0990000001")
        P[name] = {"student": st, "enrollment": enr, "family": one("SELECT family_id FROM students WHERE id=:i", i=st)[0], "charges": [charge(A, enr, sec, m) for m in months]}
    # a little brother in the primary school: same family, other section
    st, enr = D.pupil(A, "PRIMAIRE", "FRERE")
    sql("UPDATE students SET family_id=:f WHERE id=:i", f=P["MOIS"]["family"], i=st)
    P["FRERE"] = {"student": st, "enrollment": enr, "charges": [charge(A, enr, "PRIMAIRE", "10")]}
    return P


def charge(A: dict, enr, sec: str, code: str):
    ch = uuid.uuid4(); label, order, due = {"09": ("Septembre", 1, "2026-09-30"), "10": ("Octobre", 2, "2026-10-31")}[code]
    sql("""INSERT INTO finance_charges(id,school_id,enrollment_id,label,currency,net_amount,paid_amount,periodicity,period_label,period_order,due_date,fee_type_id,schedule_id)
           VALUES(:i,:s,:e,:l,'CDF',20000,0,'MONTHLY',:l,:o,:d,:f,:sch)""", i=ch, s=A["id"], e=enr, l=label, o=order, d=due, f=A["fee"], sch=A["sched"][sec, code])
    return ch


def pay(A: dict, desk, actor, who: dict, amount: int) -> None:
    p = uuid.uuid4()
    sql("""INSERT INTO finance_payments(id,school_id,enrollment_id,cash_session_id,actor_user_id,amount,currency,receipt_number,idempotency_key)
           VALUES(:i,:s,:e,:c,:u,:a,'CDF',:r,:k)""", i=p, s=A["id"], e=who["enrollment"], c=desk, u=actor.user_id, a=amount, r=f"AG-{p.hex[:10]}", k=f"ag-{p}")
    sql("INSERT INTO finance_payment_allocations(school_id,payment_id,charge_id,amount) VALUES(:s,:p,:c,:a)", s=A["id"], p=p, c=who["charges"][0], a=amount)
    sql("UPDATE finance_charges SET paid_amount=paid_amount+:a WHERE id=:c", a=amount, c=who["charges"][0])


def run(A: dict, B: dict) -> None:
    print("\n== Agent finance (23/12/2026)")
    P = fixture(A)
    cashier = actor_for("CAISSIER", A["id"])
    c = as_(cashier)
    lists = lambda actor=cashier: as_(actor).get(BASE + "/families").json()          # noqa: E731
    ids = lambda rows: [r["family_id"] for r in rows]                                 # noqa: E731
    fam = lambda n: str(P[n]["family"])                                               # noqa: E731
    r = c.get(BASE + "/families")
    check("liste lisible par le caissier", r.status_code == 200, r.text[:300])
    if r.status_code != 200:
        return
    d = r.json()
    check("5 autres familles + la famille MOIS, la plus en retard d’abord", len(d["call"]) == 6 and d["call"][0]["family_id"] == fam("LONG"), [(f["family_name"], f["months_late"]) for f in d["call"]])
    mois = next(f for f in d["call"] if f["family_id"] == fam("MOIS"))
    check("deux enfants sur une seule ligne, 40 000 FC", len(mois["children"]) == 2 and float(mois["amounts"][0]["remaining"]) == 40000, mois)
    letter = mois["message"]["letter"]
    check("le message porte le nom de l’école, les deux enfants et le total", letter.startswith(f"ÉCOLE A {RUN}") and letter.count("•") == 2 and "Total : 40 000 FC" in letter and "La Direction" in letter, letter)
    total = c.get("/api/v1/finance/recovery/direction-report?currency=CDF").json()["total"]["remaining"]
    check("même total que « Qui n’a pas payé ? »", sum(float(a["remaining"]) for f in d["call"] for a in f["amounts"]) == float(total), total)

    print("\n-- laissées tranquilles")
    sql("INSERT INTO finance_charge_deferrals(school_id,charge_id,until_date,reason,created_by) VALUES(:s,:c,:d,'Accord direction',:u)", s=A["id"], c=P["REPORT"]["charges"][0], d=TODAY + timedelta(days=9), u=cashier.user_id)
    sql("INSERT INTO finance_payment_rhythms(school_id,enrollment_id,amount,currency,start_month,reason,created_by) VALUES(:s,:e,10000,'CDF',:m,'Accord famille',:u)", s=A["id"], e=P["PLAN"]["enrollment"], m=TODAY.replace(day=1), u=cashier.user_id)
    left = ids(lists()["call"])
    check("frais reporté : famille laissée tranquille", fam("REPORT") not in left, left)
    check("plan de paiement tout neuf : famille laissée tranquille", fam("PLAN") not in left, left)
    sql("UPDATE finance_payment_rhythms SET created_at=now()-interval '100 days' WHERE enrollment_id=:e", e=P["PLAN"]["enrollment"])
    plan = next((f for f in lists()["call"] if f["family_id"] == fam("PLAN")), None)
    check("plan non suivi : la famille revient avec le motif", bool(plan) and "Plan de paiement non suivi" in plan["reasons"], plan)

    print("\n-- la réponse de la famille")
    post = lambda body, actor=cashier, **h: as_(actor).post(BASE + "/contacts", json=body, headers={**key(), **h})          # noqa: E731
    promise = {"family_id": fam("LONG"), "outcome": "PROMISE", "promised_on": str(TODAY + timedelta(days=3))}
    before = tuple(one("SELECT count(*),coalesce(sum(paid_amount),0),coalesce(sum(net_amount),0) FROM finance_charges WHERE school_id=:s", s=A["id"]))
    k = key()
    r1, r2 = c.post(BASE + "/contacts", json=promise, headers=k), c.post(BASE + "/contacts", json=promise, headers=k)
    check("promesse notée (201), rejouée avec la même clé : une seule réponse", (r1.status_code, r1.json()) == (201, r2.json())
          and one("SELECT count(*) FROM finance_family_contacts WHERE family_id=:f", f=fam("LONG"))[0] == 1, f"{r1.status_code} {r1.text[:200]} | {r2.text[:120]}")
    d = lists()
    check("la famille attend sa date", fam("LONG") in ids(d["waiting"]) and fam("LONG") not in ids(d["call"]))
    check("même clé, autre réponse : refusée (409)", c.post(BASE + "/contacts", json={**promise, "outcome": "UNREACHABLE", "promised_on": None}, headers=k).status_code == 409)
    check("date passée : refusée avec une phrase claire (422)", (x := post({**promise, "promised_on": str(TODAY - timedelta(days=1))})).status_code == 422 and "aujourd" in x.text, x.text[:200])
    check("contestation sans motif : refusée (422)", post({"family_id": fam("PETIT"), "outcome": "DISPUTE"}).status_code == 422)
    check("injoignable : à rappeler demain", post({"family_id": fam("PETIT"), "outcome": "UNREACHABLE"}).status_code == 201 and fam("PETIT") in ids(lists()["tried"]))
    check("contestation : classée à part avec son motif", post({"family_id": fam("PETIT"), "outcome": "DISPUTE", "note": "Dit avoir payé octobre"}).status_code == 201
          and "Dit avoir payé octobre" in lists()["dispute"][0]["reasons"][0])
    check("chaque réponse est au journal", one("SELECT count(*) FROM audit_events WHERE school_id=:s AND action='FINANCE_FAMILY_ANSWER_RECORDED'", s=A["id"])[0] == 3)

    print("\n-- sans réseau, puis la date passe")
    late = post({"family_id": fam("MOIS"), "outcome": "PROMISE", "promised_on": str(TODAY - timedelta(days=2))}, **OUTBOX(NOW - timedelta(days=4)))
    check("promesse notée il y a 4 jours sans réseau : acceptée à sa vraie date", late.status_code == 201, late.text[:200])
    first = lists()["call"][0]
    check("date dépassée sans paiement : la famille revient en tête", first["family_id"] == fam("MOIS") and first["promise_broken"] and "Promesse non tenue" in first["reasons"][0], first["reasons"])
    desk = uuid.uuid4()
    sql("INSERT INTO finance_cash_sessions(id,school_id,membership_id,business_date) VALUES(:i,:s,:m,:d)", i=desk, s=A["id"], m=cashier.membership_id, d=TODAY - timedelta(days=1))
    pay(A, desk, cashier, P["FRERE"], 20000)
    mois = next(f for f in lists()["call"] if f["family_id"] == fam("MOIS"))
    check("payé pour le petit frère : plus jamais dite « promesse non tenue »", not mois["promise_broken"] and "payé une partie" in mois["reasons"][0], mois["reasons"])

    print("\n-- droits, sections, autre école")
    prim = actor_for("CAISSIER", A["id"], scope=("SECTION", "PRIMAIRE"))
    seen = lists(prim)
    check("lecteur du primaire : seulement ses élèves", all(ch["class_label"] and "SECOND" not in ch["class_label"].upper() for k2 in ("call", "waiting", "tried", "dispute") for f in seen[k2] for ch in f["children"])
          and fam("LONG") not in ids(seen["call"] + seen["waiting"]), ids(seen["call"]))
    check("il ne note rien pour une famille d’une autre section (404)", post(promise, prim).status_code == 404)
    other = actor_for("CAISSIER", B["id"])
    check("une autre école ne voit et ne note rien", not any(lists(other)[k2] for k2 in ("call", "waiting", "tried", "dispute")) and post(promise, other).status_code == 404)
    for role in ("PROMOTEUR", "RESPONSABLE_FINANCE"):
        boss = actor_for(role, A["id"])
        check(f"{role} : lit la liste, ne note pas", (x := as_(boss).get(BASE + "/families")).status_code == 200 and not x.json()["may_record"] and "message" not in x.text and post(promise, boss).status_code == 403, x.text[:120])
    plain = actor_for("INTENDANT", A["id"])
    check("INTENDANT : liste refusée (403), rien pour lui aujourd’hui dans la finance", as_(plain).get(BASE + "/families").status_code == 403
          and not {t["code"] for t in as_(plain).get(BASE + "/today").json()["tasks"]} & {"FAMILIES", "DISPUTES", "MY_DESK_LATE", "CLASSES"})

    print("\n-- À faire aujourd’hui")
    codes = lambda actor: [t["code"] for t in as_(actor).get(BASE + "/today").json()["tasks"]]           # noqa: E731
    mine = codes(cashier)
    check("caissier : sa caisse d’hier d’abord, puis les familles", mine[:1] == ["MY_DESK_LATE"] and "FAMILIES" in mine and "DESKS_LATE" not in mine, mine)
    boss = codes(actor_for("PROMOTEUR", A["id"]))
    check("promoteur : la caisse restée ouverte et la contestation, pas « familles à contacter »", {"DESKS_LATE", "DISPUTES"} <= set(boss) and "FAMILIES" not in boss, boss)
    check("cinq choses au plus", max(len(mine), len(boss)) <= 5)

    print("\n-- jamais l’argent, jamais d’effacement")
    after = tuple(one("SELECT count(*),coalesce(sum(paid_amount),0),coalesce(sum(net_amount),0) FROM finance_charges WHERE school_id=:s", s=A["id"]))
    check("les réponses n’ont touché aucun frais (seul le paiement de l’essai compte)", after == (before[0], before[1] + 20000, before[2]), f"{before} {after}")
    rights = {r[0] for r in sql("SELECT privilege_type FROM information_schema.role_table_grants WHERE table_name='finance_family_contacts' AND grantee='edusync_tenant'")}
    check("la base elle-même interdit de modifier ou d’effacer une réponse", rights == {"SELECT", "INSERT"}, rights)


def main() -> int:
    run(school("A"), school("B"))
    H.CLIENT.__exit__(None, None, None)
    fails = [r for r in H.RESULTS if r[0] == "FAIL"]
    print(f"\n{len(H.RESULTS) - len(fails)}/{len(H.RESULTS)} PASS · {len(fails)} FAIL")
    return 1 if fails else 0


if __name__ == "__main__":
    raise SystemExit(main())
