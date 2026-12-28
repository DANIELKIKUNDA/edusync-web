"""« Préparer la nouvelle année » — real HTTP + real PostgreSQL (owner, 2026-12-28).

The settings of the year before are taken over in one gesture: open classes, prices, discounts, admission list, official
classes and programmes, deliberation criteria. Never the pupils, the payments, the calendar nor the teachers. Run twice, it only
completes. Another school's year does not exist. CI=true, localhost only. Exits 1 on any FAIL.
"""
from __future__ import annotations

import sys
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import three_roles_postgres_integration as H  # noqa: E402
from three_roles_postgres_integration import RESULTS, actor_for, as_, check, one, school, sql  # noqa: E402

YEARS = "/api/v1/settings/academic-years"
key = lambda: {"Idempotency-Key": uuid.uuid4().hex}


def settings(a: dict) -> None:
    s, y, p1, s1 = a["id"], a["year"], a["classes"]["PRIMAIRE"], a["classes"]["SECONDAIRE"]
    for code, label, period in (("SCOLN", "Minerval", "MONTHLY"), ("INSCN", "Inscription", "ONE_TIME")):
        a[code] = uuid.uuid4()
        sql("INSERT INTO fee_types(id,school_id,code,label,periodicity,default_currency,regulatory,enabled) VALUES(:i,:s,:c,:l,:p,'USD',false,true)", i=a[code], s=s, c=code, l=label, p=period)
    sql("INSERT INTO school_billing_policy(school_id,billing_months) VALUES(:s,'[\"09\",\"10\",\"11\"]') ON CONFLICT (school_id) DO UPDATE SET billing_months=EXCLUDED.billing_months", s=s)
    price = """INSERT INTO tariffs(school_id,academic_year_id,fee_type_id,class_id,scope_type,scope_ref,effective_from,status,currency,amount)
               VALUES(:s,:y,:f,:c,:t,:r,CAST(:d AS date),'ACTIVE','USD',:a)"""
    sql(price, s=s, y=y, f=a["SCOLN"], c=None, t="SCHOOL", r="*", d="2026-09-01", a=30)
    sql(price, s=s, y=y, f=a["SCOLN"], c=s1, t="CLASS", r=str(s1), d="2026-10-01", a=45)
    sql(price, s=s, y=y, f=a["INSCN"], c=None, t="SCHOOL", r="*", d="2026-09-01", a=10)
    pol, rule = uuid.uuid4(), uuid.uuid4()
    sql("INSERT INTO finance_exigibility_policies(id,school_id,academic_year_id,version,status,effective_from,approved_at) VALUES(:i,:s,:y,1,'ACTIVE','2026-09-01',now())", i=pol, s=s, y=y)
    sql("INSERT INTO finance_exigibility_rules(id,school_id,policy_id,fee_type_id,prior_mode) VALUES(:i,:s,:p,:f,'NOT_APPLICABLE')", i=rule, s=s, p=pol, f=a["SCOLN"])
    sql("INSERT INTO finance_exigibility_day_bands(school_id,rule_id,first_day,last_day,percent) VALUES(:s,:r,1,15,100),(:s,:r,16,24,50),(:s,:r,25,NULL,0)", s=s, r=rule)
    sql("INSERT INTO school_classes(school_id,academic_year_id,section_id,code,label,enabled,status) SELECT school_id,academic_year_id,section_id,'FERMEE','Fermée',false,'INACTIVE' FROM school_classes WHERE id=:c", c=p1)
    sql("INSERT INTO school_benefit_policies(school_id,academic_year_id,benefit_type,enabled,min_children,discount_percent) VALUES(:s,:y,'LARGE_FAMILY',true,3,20)", s=s, y=y)
    sql("INSERT INTO school_admission_conditions(school_id,academic_year_id,fee_type_id,label,scope_type,scope_ref,scope_refs) VALUES(:s,:y,:f,'Inscription','CLASS',:c,ARRAY[:c]::varchar[])", s=s, y=y, f=a["INSCN"], c=str(s1))
    sql("INSERT INTO pedagogy_class_links(class_id,school_id,ref_class_code) VALUES(:c,:s,'1CG')", c=s1, s=s)
    prog = uuid.uuid4()
    sql("INSERT INTO pedagogy_programmes(id,school_id,academic_year_id,ref_class_code,structure,status,validated_at) VALUES(:i,:s,:y,'1CG','SEMESTRIEL','VALIDATED',now())", i=prog, s=s, y=y)
    sql("""INSERT INTO pedagogy_programme_lines(programme_id,school_id,course_code,sort_order,source,mandatory,semester_structure,has_exam,calculable,max_p1,max_p2,max_ex1,max_p3,max_p4,max_ex2,max_p5,max_p6,max_ex3)
           SELECT :p,:s,course_code,sort_order,'OFFICIEL',mandatory,true,has_exam,calculable,max_p1,max_p2,max_ex1,max_p3,max_p4,max_ex2,max_p5,max_p6,max_ex3 FROM ref_programme_lines WHERE class_code='1CG'""", p=prog, s=s)
    sql("INSERT INTO pedagogy_deliberation_criteria(school_id,academic_year_id,scope,scope_key,deliberate_from,success,light_margin) VALUES(:s,:y,'CLASS',:c,40,50,10)", s=s, y=y, c=str(s1))


def main() -> int:
    A, B = school("NA"), school("NB")
    settings(A)
    admin, other = actor_for("ADMIN_SYSTEME_ECOLE", A["id"]), actor_for("ADMIN_SYSTEME_ECOLE", B["id"])
    count = lambda table, y: one(f"SELECT count(*) FROM {table} WHERE school_id=:s AND academic_year_id=:y", s=A["id"], y=y)[0]

    r = as_(admin).get(f"{YEARS}/{A['year']}/to-carry-over")
    check("ce qui sera repris est compté avant d’écrire", r.status_code == 200 and r.json() == {"CLASSES": 2, "PRICES": 3, "ARRIVALS": 1, "DISCOUNTS": 1, "ADMISSION": 1, "PROGRAMMES": 1, "CRITERIA": 1}, r.text)
    check("une autre école ne voit pas cette année", as_(other).get(f"{YEARS}/{A['year']}/to-carry-over").status_code == 404)
    check("la caisse n’a pas ce droit", as_(actor_for("CAISSIER", A["id"])).get(f"{YEARS}/{A['year']}/to-carry-over").status_code == 403)

    made = {}
    for prices, code, start, end in (("SAME", "2027-2028", "2027-09-06", "2028-07-01"), ("TO_CONFIRM", "2028-2029", "2028-09-04", "2029-07-01")):
        y = as_(admin).post(YEARS, headers=key(), json={"code": code, "label": code, "start_date": start, "end_date": end})
        made[prices] = y.json()["id"]
    same, later = made["SAME"], made["TO_CONFIRM"]
    copy = lambda target, prices, who=admin, k=None: as_(who).post(f"{YEARS}/{target}/copy-configuration", headers=k or key(), json={"source_year_id": str(A["year"]), "prices": prices, "arrivals": prices if prices != "X" else "SAME"})
    check("une autre école ne peut rien reprendre", copy(same, "SAME", other).status_code == 404 and count("school_classes", same) == 0)
    k = key()
    r = copy(same, "SAME", k=k)
    check("tout est repris en un geste", r.status_code == 200 and r.json()["carried"] == {"CLASSES": 2, "PRICES": 3, "ARRIVALS": 1, "DISCOUNTS": 1, "ADMISSION": 1, "PROGRAMMES": 1, "CRITERIA": 1}, r.text)
    check("ce qui reste à faire est dit", r.status_code == 200 and r.json()["left"] == ["ACTIVATE", "CALENDAR", "TEACHERS"], r.text)
    check("le même envoi rejoué rend la même réponse", copy(same, "SAME", k=k).json() == r.json())
    twin = one("SELECT id FROM school_classes WHERE school_id=:s AND academic_year_id=:y AND code='SEC-1A'", s=A["id"], y=same)[0]
    check("la classe fermée ne revient pas", one("SELECT count(*) FROM school_classes WHERE school_id=:s AND academic_year_id=:y AND code='FERMEE'", s=A["id"], y=same)[0] == 0)
    p = one("SELECT class_id,scope_ref,effective_from::text,status,amount FROM tariffs WHERE academic_year_id=:y AND scope_type='CLASS'", y=same)
    check("le prix d’une classe suit sa nouvelle classe et sa date", tuple(p[:4]) == (twin, str(twin), "2027-10-01", "ACTIVE") and p[4] == 45, p)
    due = sql("SELECT period_code,due_date::text,amount FROM fee_schedules WHERE class_id=:c AND fee_type_id=:f ORDER BY due_date", c=twin, f=A["SCOLN"])
    check("mêmes prix : les mois à payer de la nouvelle année sont prêts", [(d[0], d[1], int(d[2])) for d in due] == [("09", "2027-09-01", 30), ("10", "2027-10-01", 45), ("11", "2027-11-01", 45)], due)
    part = {(m["period_code"], m["status"]): float(m["exigible"]) for m in as_(admin).get("/api/v1/settings/annual-exigibility-preview/class", params={
        "year_id": same, "class_id": str(twin), "financial_entry_date": "2027-10-20"}).json()}
    check("la même règle d’arrivée : arrivé le 20 octobre, septembre non dû, la moitié d’octobre, novembre entier",
          part == {("09", "NOT_APPLICABLE"): 0, ("10", "DUE"): 22.5, ("11", "DUE"): 45}, part)
    a = one("SELECT scope_ref,scope_refs FROM school_admission_conditions WHERE academic_year_id=:y", y=same)
    check("la condition d’admission suit la nouvelle classe", a[0] == str(twin) and a[1] == [str(twin)], a)
    lines = lambda y: one("SELECT count(*) FROM pedagogy_programme_lines l JOIN pedagogy_programmes p ON p.id=l.programme_id WHERE p.academic_year_id=:y", y=y)[0]
    check("le programme est en service avec tous ses cours", lines(same) == lines(A["year"]) > 5 and one("SELECT ref_class_code FROM pedagogy_class_links WHERE class_id=:c", c=twin)[0] == "1CG")
    check("les critères de délibération suivent la classe", one("SELECT scope_key FROM pedagogy_deliberation_criteria WHERE academic_year_id=:y", y=same)[0] == str(twin))
    check("aucun élève, aucun calendrier", count("enrollments", same) == 0 and count("pedagogy_calendars", same) == 0)
    again = copy(same, "SAME")
    check("une deuxième fois ne double rien", again.status_code == 200 and set(again.json()["carried"].values()) == {0} and count("tariffs", same) == 3 and count("school_classes", same) == 2, again.text)

    r = copy(later, "TO_CONFIRM")
    check("prix à revoir : repris, en attente, et rien n’est encore dû", r.status_code == 200 and r.json()["left"][0] == "PRICES" and count("fee_schedules", later) == 0
          and {x[0] for x in sql("SELECT status FROM tariffs WHERE academic_year_id=:y", y=later)} == {"PENDING_OFFICIAL"}, r.text)
    policy = lambda y: [tuple(x) for x in sql("SELECT status,version,effective_from::text FROM finance_exigibility_policies WHERE academic_year_id=:y", y=y)]
    check("règle d’arrivée à revoir : un brouillon, et l’école est prévenue avant la rentrée", policy(later) == [("DRAFT", 1, "2028-09-04")] and "ARRIVALS" in r.json()["left"], (policy(later), r.text))
    check("une seule règle d’arrivée par année, celle d’avant intacte", policy(same) == [("ACTIVE", 1, "2027-09-06")] and policy(A["year"]) == [("ACTIVE", 1, "2026-09-01")], policy(same))
    check("l’année en cours ne reçoit rien", copy(A["year"], "SAME").status_code == 409)
    check("un choix inconnu est refusé", copy(later, "X").status_code == 422)
    check("l’année d’avant n’a pas changé", count("school_classes", A["year"]) == 3 and count("tariffs", A["year"]) == 3)
    check("l’histoire de l’école le garde", one("SELECT count(*) FROM audit_events WHERE school_id=:s AND action='ACADEMIC_YEAR_CONFIGURATION_COPIED'", s=A["id"])[0] == 3)

    bad = [n for state, n in RESULTS if state == "FAIL"]
    print(f"\n{len(RESULTS) - len(bad)}/{len(RESULTS)} contrôles réussis")
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
