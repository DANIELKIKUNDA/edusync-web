"""Changement de classe et frais — real HTTP + real PostgreSQL (owner, 2026-12-24 and 25).

From HP to TCC on 15 November: September and October keep the HP price, November and after the TCC price; the year is never
recomputed. A dearer month already paid leaves a balance the cash desk collects; a cheaper one gives the family an advance.

    python tools/local/isolated_db.py env <db> -- ../.venv/Scripts/python.exe ../tools/ci/class_change_fees_postgres_integration.py
"""
from __future__ import annotations

import sys
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import direction_report_postgres_integration as D  # noqa: E402
import three_roles_postgres_integration as H  # noqa: E402
from three_roles_postgres_integration import actor_for, as_, check, key, one, school, sql  # noqa: E402

MONTHS = [("09", "Septembre", "2026-09-01"), ("10", "Octobre", "2026-10-01"), ("11", "Novembre", "2026-11-01"), ("12", "Décembre", "2026-12-01"), ("06", "Juin", "2027-06-01")]
CHANGE = "2026-11-15"


def fixture(A: dict) -> dict:
    sid, y, hp = A["id"], A["year"], str(A["classes"]["SECONDAIRE"])
    tcc, fees = str(uuid.uuid4()), {k: uuid.uuid4() for k in ("MINERVAL", "JURY_HP", "LABO_TCC", "INSCRIPTION")}
    sql("""INSERT INTO school_classes SELECT (jsonb_populate_record(c,jsonb_build_object('id',CAST(:n AS text),'code','TCC-1','label','1re TCC','reference_code',NULL))).* FROM school_classes c WHERE c.id=:c""", n=tcc, c=hp)
    policy, rule = uuid.uuid4(), uuid.uuid4()
    for code, i in fees.items():
        sql("INSERT INTO fee_types(id,school_id,code,label,periodicity,default_currency,regulatory,enabled) VALUES(:i,:s,:c,:c,:p,'USD',false,true)",
            i=i, s=sid, c=code, p="MONTHLY" if code == "MINERVAL" else "ONE_TIME")
    sql("INSERT INTO finance_exigibility_policies(id,school_id,academic_year_id,version,status,effective_from,approved_at) VALUES(:i,:s,:y,1,'ACTIVE','2026-09-01',now())", i=policy, s=sid, y=y)
    sql("INSERT INTO finance_exigibility_rules(id,school_id,policy_id,fee_type_id,prior_mode) VALUES(:i,:s,:p,:f,'FULL')", i=rule, s=sid, p=policy, f=fees["MINERVAL"])
    sql("INSERT INTO finance_exigibility_day_bands(school_id,rule_id,first_day,last_day,percent) VALUES(:s,:r,1,NULL,100)", s=sid, r=rule)
    line = """INSERT INTO fee_schedules(id,school_id,academic_year_id,class_id,fee_type_id,period_code,period_label,period_order,due_date,amount,currency)
              VALUES(:i,:s,:y,:c,:f,:p,:l,:o,:d,:a,'USD')"""
    for cls, amount in ((hp, 60), (tcc, 80)):
        for n, (code, label, due) in enumerate(MONTHS, 1):
            sql(line, i=uuid.uuid4(), s=sid, y=y, c=cls, f=fees["MINERVAL"], p=code, l=label, o=n, d=due, a=amount)
        sql(line, i=uuid.uuid4(), s=sid, y=y, c=cls, f=fees["INSCRIPTION"], p="*", l=None, o=None, d="2026-09-01", a=amount // 10)
    sql(line, i=uuid.uuid4(), s=sid, y=y, c=hp, f=fees["JURY_HP"], p="*", l=None, o=None, d="2027-05-01", a=15)
    sql(line, i=uuid.uuid4(), s=sid, y=y, c=tcc, f=fees["LABO_TCC"], p="*", l=None, o=None, d="2027-01-01", a=25)
    return {"hp": hp, "tcc": tcc}


def pupil(A: dict, name: str, cls: str, charges: bool = True) -> tuple[str, str]:
    st, en = D.pupil(A, "SECONDAIRE", name)
    sql("UPDATE enrollments SET class_id=:c WHERE id=:e", c=cls, e=en)
    sql("INSERT INTO class_assignments(school_id,student_id,enrollment_id,class_id,effective_from,reason) VALUES(:s,:st,:e,:c,'2026-09-01','ENROLLMENT')", s=A["id"], st=st, e=en, c=cls)
    if charges:
        generate(A, en)
    return str(st), str(en)


def generate(A: dict, en, replace: bool = False) -> None:
    from edusync.adapters.postgres_fee_schedules import PostgresFeeScheduleRepository
    with H.ENGINE.begin() as c:
        PostgresFeeScheduleRepository(c).generate_charges_for_enrollment(A["id"], uuid.UUID(str(en)), replace=replace)


def fees_of(en: str) -> dict:
    """fee + period → (net after decisions, paid)."""
    with H.ENGINE.connect() as c:
        from sqlalchemy import text
        return {f"{r[0]}{r[1]}": (int(r[2]), int(r[3])) for r in c.execute(text("""SELECT f.code||' ',s.period_code,v.effective_net_amount,v.paid_amount FROM finance_charge_effective v
            JOIN finance_charges fc ON fc.id=v.id JOIN fee_schedules s ON s.id=fc.schedule_id JOIN fee_types f ON f.id=s.fee_type_id WHERE v.enrollment_id=:e AND v.status='ACTIVE'"""), {"e": en}).all()}


def pay(en: str, periods: dict) -> None:
    for period, amount in periods.items():
        sql("UPDATE finance_charges c SET paid_amount=:a FROM fee_schedules s WHERE s.id=c.schedule_id AND s.period_code=:p AND c.enrollment_id=:e", a=amount, p=period, e=en)


def run(A: dict) -> None:
    print("\n== Changement de classe et frais (25/12/2026)")
    f = fixture(A)
    office = actor_for("ADMIN_SYSTEME_ECOLE", A["id"], extra={"students.class.change", "students.lifecycle.abandon", "students.lifecycle.reintegrate"})
    move = lambda st, cls, day=CHANGE: as_(office).post(f"/api/v1/schooling/students/{st}/class-change", headers=key(),                                  # noqa: E731
                                                        json={"class_id": cls, "effective_date": day, "reason": "Change d’option"})
    st, en = pupil(A, "VERSTCC", f["hp"])
    check("au départ, tout est au prix HP", fees_of(en)["MINERVAL 11"] == (60, 0) and fees_of(en)["JURY_HP *"] == (15, 0), fees_of(en))
    pay(en, {"09": 60, "10": 60, "11": 60, "06": 60})
    sql("UPDATE finance_charges SET paid_amount=net_amount WHERE enrollment_id=:e AND label LIKE 'INSCRIPTION%'", e=en)
    r = move(st, f["tcc"])
    now = fees_of(en)
    check("le changement n’est plus bloqué par les frais", r.status_code == 200, r.text[:400])
    check("septembre, octobre et l’inscription restent au prix HP", now["MINERVAL 09"] == (60, 60) and now["MINERVAL 10"] == (60, 60) and now["INSCRIPTION *"] == (6, 6), now)
    check("novembre et les mois suivants sont au prix TCC ; ce qui est payé reste payé", (now["MINERVAL 11"], now["MINERVAL 12"], now["MINERVAL 06"]) == ((80, 60), (80, 0), (80, 60)), now)
    check("le frais propre à HP s’arrête, celui de TCC arrive", "JURY_HP *" not in now and now["LABO_TCC *"] == (25, 0) and len(now) == 7, now)
    check("la réponse le dit", r.json()["fees"] == {"since": "2026-11-01", "new_price": 4, "stopped": 1, "kept": 0, "advance": False}, r.json().get("fees"))
    generate(A, en, replace=True); generate(A, en)
    check("réappliquer les barèmes ne réclame jamais septembre au prix TCC", fees_of(en) == now, fees_of(en))

    cash = as_(actor_for("CAISSIER", A["id"]))
    cash.post("/api/v1/finance/cash/open", json={"opening_cdf": "0", "opening_usd": "0"}, headers=key())
    line = lambda p: str(one("SELECT c.id FROM finance_charges c JOIN fee_schedules s ON s.id=c.schedule_id WHERE c.enrollment_id=:e AND s.period_code=:p", e=en, p=p)[0])   # noqa: E731
    collect = lambda p: cash.post("/api/v1/finance/checkout/collect", json={"enrollment_id": en, "charge_ids": [line(p)], "amount": "20", "currency": "USD"}, headers=key())  # noqa: E731
    r = collect("11")
    check("juin, exigé à l’inscription, se complète d’abord (règle de la caisse, inchangée)", r.status_code == 409 and "inscription" in r.text, r.text[:200])
    r = collect("06")
    check("la caisse encaisse la différence de juin : 20", r.status_code in (200, 201) and fees_of(en)["MINERVAL 06"] == (80, 80), r.text[:300])
    r = collect("11")
    check("la caisse encaisse la différence de novembre : 20", r.status_code in (200, 201) and fees_of(en)["MINERVAL 11"] == (80, 80), r.text[:300])

    ver = lambda: str(one("SELECT version FROM students WHERE id=:i", i=st)[0])                                                                       # noqa: E731
    out = as_(office).post(f"/api/v1/schooling/students/{st}/abandon", headers={**key(), "If-Match": ver()}, json={"effective_date": "2026-12-10", "reason": "Essai"})
    back = as_(office).post(f"/api/v1/schooling/students/{st}/reintegrate", headers={**key(), "If-Match": ver()}, json={"effective_date": "2026-12-12", "reason": "Essai"})
    check("abandon puis retour : le frais HP ne revient pas", out.status_code == back.status_code == 200 and "JURY_HP *" not in fees_of(en) and fees_of(en)["LABO_TCC *"] == (25, 0), (out.text[:200], back.text[:200], fees_of(en)))

    st, en = pupil(A, "VERSHP", f["tcc"])
    pay(en, {"09": 80, "10": 80, "11": 80})
    r = move(st, f["hp"]); now = fees_of(en)
    funds = lambda: [int(x[0]) for x in _all("SELECT amount FROM finance_advance_fund_state WHERE enrollment_id=:e AND status='ACTIF'", e=en)]             # noqa: E731
    check("classe moins chère : novembre au prix HP, le trop-payé devient une avance de 20", r.status_code == 200 and now["MINERVAL 11"] == (60, 80) and now["MINERVAL 12"] == (60, 0)
          and funds() == [20] and r.json()["fees"]["advance"] is True, (r.text[:300], now, funds()))
    generate(A, en, replace=True)
    check("réappliquer les barèmes ne bloque pas l’école et garde l’avance", fees_of(en) == now and funds() == [20], (fees_of(en), funds()))
    r = move(st, f["tcc"], "2026-11-20"); now = fees_of(en)
    check("retour dans la même période : novembre redevient 80, l’avance est retirée", r.status_code == 200 and now["MINERVAL 11"] == (80, 80) and funds() == [] and now["LABO_TCC *"] == (25, 0), (r.text[:300], now, funds()))


    st, en = pupil(A, "BAREMETARDIF", f["hp"], charges=False)
    r = move(st, f["tcc"])
    from edusync.adapters.postgres_fee_schedules import PostgresFeeScheduleRepository
    sql("DELETE FROM finance_charges WHERE enrollment_id=:e", e=en)
    generate(A, en); now = fees_of(en)
    check("barèmes appliqués après le changement : chaque mois au prix de la classe de ce mois", r.status_code == 200 and now == {"MINERVAL 09": (60, 0), "MINERVAL 10": (60, 0),
          "INSCRIPTION *": (6, 0), "MINERVAL 11": (80, 0), "MINERVAL 12": (80, 0), "MINERVAL 06": (80, 0), "LABO_TCC *": (25, 0)}, (r.text[:200], now))
    hp = {r[0]: r for r in _all("SELECT s.period_code,s.amount,s.due_date,s.period_label,s.period_order,f.id,f.label FROM fee_schedules s JOIN fee_types f ON f.id=s.fee_type_id WHERE s.class_id=:c AND f.code='MINERVAL'", c=f["hp"])}
    with H.ENGINE.begin() as c:
        x = hp["10"]
        PostgresFeeScheduleRepository(c)._upsert_schedule(A["id"], A["year"], uuid.UUID(f["hp"]), {"id": x[5], "label": x[6]}, "10", x[3], x[4], x[2], x[1], "USD", None)
    check("réappliquer le barème de HP ne change rien pour l’élève parti en TCC", fees_of(en) == now, fees_of(en))


def _all(statement: str, **params):
    from sqlalchemy import text
    with H.ENGINE.connect() as c:
        return c.execute(text(statement), params).all()


def main() -> int:
    run(school("A"))
    H.CLIENT.__exit__(None, None, None)
    fails = [r for r in H.RESULTS if r[0] == "FAIL"]
    print(f"\n{len(H.RESULTS) - len(fails)}/{len(H.RESULTS)} PASS · {len(fails)} FAIL")
    return 1 if fails else 0


if __name__ == "__main__":
    raise SystemExit(main())
