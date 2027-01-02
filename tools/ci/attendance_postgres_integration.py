"""Présences, étape 1 — real HTTP + real PostgreSQL (owner, 2026-12-24).

The titular calls his class only, a director his section; a call is made once, also on replay; nobody calls on a day off, in
advance or twice; a correction keeps the old value; the averages; another school sees nothing; without the module, nothing.

    python tools/local/isolated_db.py env <db> -- ../.venv/Scripts/python.exe ../tools/ci/attendance_postgres_integration.py
"""
from __future__ import annotations

import sys
import uuid
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parent))
import direction_report_postgres_integration as D  # noqa: E402
import three_roles_postgres_integration as H  # noqa: E402
from three_roles_postgres_integration import actor_for, as_, check, key, one, school, sql  # noqa: E402

BASE = "/api/v1/pedagogy/attendance"
NOW = datetime.now(ZoneInfo("Africa/Lubumbashi"))
TODAY = NOW.date()


def back(n: int) -> date:
    """The n-th last day before today that is no Sunday."""
    d = TODAY
    while n:
        d -= timedelta(days=1)
        n -= d.weekday() != 6
    return d


def module(A: dict) -> None:
    sql("INSERT INTO saas_entitlements(school_id,module_code,source,status,reason) VALUES(:s,'ACADEMIC','MANUAL','ACTIVE','essai') ON CONFLICT DO NOTHING", s=A["id"])


def run(A: dict, B: dict) -> None:
    sec, pri = A["classes"]["SECONDAIRE"], A["classes"]["PRIMAIRE"]
    # the test runs any day of the year: the year of the school covers today
    for s in (A, B):
        sql("UPDATE academic_years SET start_date=:a,end_date=:b WHERE id=:y", a=TODAY - timedelta(days=120), b=TODAY + timedelta(days=120), y=s["year"])
    teacher, head, director = actor_for("ENSEIGNANT", A["id"]), actor_for("DIRECTEUR_ETUDES", A["id"]), actor_for("DIRECTEUR_DISCIPLINE", A["id"], scope=("SECTION", "SECONDAIRE"))
    print("\n-- le module")
    check("sans le module Pédagogie : refusé", as_(teacher).get(BASE + "/day").status_code == 403)
    module(A); module(B)
    sql("INSERT INTO pedagogy_class_titulars(class_id,school_id,membership_id) VALUES(:c,:s,:m)", c=sec, s=A["id"], m=teacher.membership_id)
    sql("UPDATE enrollments SET enrolled_on=:d", d=TODAY - timedelta(days=120))
    P = [str(A["pupils"]["SECONDAIRE"])] + [str(D.pupil(A, "SECONDAIRE", n)[0]) for n in ("ALPHA", "BETA", "GAMMA")]
    kid = str(A["pupils"]["PRIMAIRE"])
    # who leaves on the first day of a month was never in the register of that month: the scene then plays one day earlier
    late = back(1).day == 1
    d1, d2 = back(1 + late), back(2 + late)

    print("\n-- jours d’école, congés, nombre d’appels")
    s = as_(head).put(BASE + "/settings", json={"saturday": True, "twice": ["PRIMAIRE"]})
    check("lundi-samedi, deux appels au primaire", s.status_code == 200 and s.json()["saturday"] and s.json()["twice"] == ["PRIMAIRE"], s.text[:200])
    check("deux appels au secondaire : refusé", as_(head).put(BASE + "/settings", json={"saturday": True, "twice": ["SECONDAIRE"]}).status_code == 422)
    for role in ("ENSEIGNANT", "PROMOTEUR"):
        check(f"{role} ne règle rien (403)", as_(actor_for(role, A["id"])).put(BASE + "/settings", json={"saturday": False, "twice": []}).status_code == 403)
    off = as_(head).post(BASE + "/settings/days-off", json={"label": "Congé d’essai", "starts_on": back(5).isoformat(), "ends_on": back(4).isoformat()})
    check("un congé s’ajoute", off.status_code == 201 and off.json()["days_off"][0]["label"] == "Congé d’essai", off.text[:200])

    call = lambda actor, cls, day, shown, absent=(), late=(), moment="ENTRY", **h: as_(actor).post(BASE + "/calls", headers=h or key(), json={          # noqa: E731
        "class_id": str(cls), "day": day.isoformat(), "moment": moment, "pupils": list(shown), "absent": list(absent), "late": list(late)})

    print("\n-- qui fait l’appel")
    mine = as_(teacher).get(BASE + "/day").json()
    check("l’enseignant voit seulement la classe dont il est titulaire", [c["class_id"] for c in mine["classes"]] == [str(sec)] and mine["classes"][0]["may_call"], mine["classes"])
    check("une classe dont il n’est pas titulaire : introuvable", call(teacher, pri, d1, [kid]).status_code == 404 and as_(teacher).get(f"{BASE}/class/{pri}").status_code == 404)
    check("le directeur de discipline du secondaire ne voit pas le primaire", {c["class_id"] for c in as_(director).get(BASE + "/day").json()["classes"]} == {str(sec)})
    check("le promoteur n’a pas la pédagogie d’office (403)", as_(actor_for("PROMOTEUR", A["id"])).get(BASE + "/day").status_code == 403)
    boss = actor_for("PROMOTEUR", A["id"], extra={"pedagogy.referential.read", "pedagogy.attendance.read"})      # his school opened it to him
    check("le promoteur suit sans faire l’appel (403)", len(as_(boss).get(BASE + "/day").json()["classes"]) == 2 and call(boss, sec, d1, P).status_code == 403)
    check("le caissier n’a rien (403)", as_(actor_for("CAISSIER", A["id"])).get(BASE + "/day").status_code == 403)

    print("\n-- faire l’appel")
    k = key()
    r = call(teacher, sec, d1, P, absent=[P[1]], late=[P[2]], **k)
    check("1 absent, 1 retard, 2 présents", r.status_code == 201 and (r.json()["present"], r.json()["absent"], r.json()["late"]) == (2, 1, 1), r.text[:200])
    again = call(teacher, sec, d1, P, absent=[P[1]], late=[P[2]], **k)
    check("le même envoi répété : un seul appel", again.status_code == 201 and again.json() == r.json(), again.text[:200])
    other = call(director, sec, d1, P)
    check("un deuxième appel de la même classe : refusé avec le nom", other.status_code == 409 and "déjà fait par Enseignant" in other.text, other.text[:200])
    check("pas d’appel à l’avance", call(head, sec, TODAY + timedelta(days=1), P).status_code == 422)
    r = call(teacher, sec, back(4), P)
    check("pas d’appel un jour de congé, le motif est dit", r.status_code == 422 and "Congé d’essai" in r.text, r.text[:200])
    check("un seul appel par jour au secondaire", call(teacher, sec, d1, P, moment="EXIT").status_code == 422)
    r = call(head, pri, d1, [kid]), call(head, pri, d1, [kid], absent=[kid], moment="EXIT")
    check("au primaire : entrée puis sortie", [x.status_code for x in r] == [201, 201], [x.text[:120] for x in r])
    made = NOW - timedelta(hours=3)
    r = call(teacher, sec, d2, P, absent=[P[1]], **key(), **{"X-EduSync-Replay": "outbox", "X-EduSync-Made-At": made.isoformat()})
    at = one("SELECT taken_at FROM attendance_rolls WHERE class_id=:c AND day=:d", c=sec, d=d2)[0]
    check("fait sans internet : l’heure gardée est celle du téléphone", r.status_code == 201 and abs((at - made).total_seconds()) < 2, f"{at} {made}")
    old = TODAY - timedelta(days=9)
    old -= timedelta(days=old.weekday() == 6)
    check("après 7 jours : le titulaire ne peut plus, la direction oui", call(teacher, sec, old, P).status_code == 422 and call(head, sec, old, P).status_code == 201)

    print("\n-- corriger")
    fix = lambda actor, pupil, status, reason, h=None: as_(actor).post(BASE + "/corrections", headers=h or key(), json={                                  # noqa: E731
        "class_id": str(sec), "day": d1.isoformat(), "moment": "ENTRY", "student_id": pupil, "status": status, "reason": reason})
    k = key()
    r = fix(teacher, P[1], "LATE", "Arrivé en retard", k), fix(teacher, P[1], "LATE", "Arrivé en retard", k)
    check("absent devient en retard, une seule fois", [x.status_code for x in r] == [201, 201] and one("SELECT count(*) FROM attendance_corrections WHERE student_id=:p", p=P[1])[0] == 1, r[0].text[:200])
    check("l’ancien état, le nouveau et le motif sont gardés", tuple(one("SELECT old_status,new_status,reason FROM attendance_corrections WHERE student_id=:p", p=P[1])) == ("ABSENT", "LATE", "Arrivé en retard"))
    check("sans motif : refusé", fix(teacher, P[2], "PRESENT", "  ·").status_code == 422)
    check("le promoteur ne corrige pas", fix(boss, P[2], "PRESENT", "Erreur de saisie").status_code == 403)

    print("\n-- lire")
    room = as_(teacher).get(f"{BASE}/class/{sec}?day={d1}").json()
    check("la feuille du jour montre chaque élève", room["calls"]["ENTRY"]["marks"][P[1]] == "LATE" and len(room["pupils"]) == 4, room["calls"])
    rep = as_(head).get(f"{BASE}/report?since={d2}&until={d1}").json()
    c = next(x for x in rep["classes"] if x["class_id"] == str(sec))
    who = {p["student_id"]: p for p in c["pupils"]}
    check("rapport : absent un jour, en retard l’autre", who[P[1]]["absent_days"] == [d2.isoformat()] and who[P[1]]["late_days"] == [d1.isoformat()], who[P[1]])
    check("le nom du titulaire et de celui qui a fait l’appel est lisible par la direction", c["titular"] and as_(head).get(f"{BASE}/class/{sec}?day={d1}").json()["calls"]["ENTRY"]["by"] == "Enseignant", c["titular"])
    check("taux de la classe : 1 absence et 2 retards sur 8", (c["absence_rate"], c["late_rate"], c["presence_rate"]) == (12.5, 25.0, 87.5), c)
    p = next(x for x in rep["classes"] if x["class_id"] == str(pri))
    check("parti avant la sortie ; appels oubliés comptés", p["pupils"][0]["left_early"] == [d1.isoformat()] and p["missing_calls"] >= 2, p)
    m = as_(teacher).get(f"{BASE}/register/{sec}?month={d1:%Y-%m}").json()
    check("registre : moyenne du mois et moyenne générale", m["figures"]["average"] is not None and m["year"]["rolls"] == 3 and m["year"]["called"] == 12 and (m["year"]["present"], m["year"]["average"], m["year"]["average_enrolled"]) == (11, 4, 4), m["year"])
    chief_desk = lambda what, pupil, day: as_(office).post(f"/api/v1/schooling/students/{pupil}/{what}", headers={**key(), "If-Match": str(one("SELECT version FROM students WHERE id=:i", i=pupil)[0])},          # noqa: E731
                                                          json={"effective_date": day.isoformat(), "reason": "Essai", "destination": "Autre école"})
    office = actor_for("ADMIN_SYSTEME_ECOLE", A["id"], extra={"students.lifecycle.abandon", "students.lifecycle.reintegrate"})
    r = chief_desk("abandon", P[3], d1)
    check("un abandon est déclaré par l’écran de l’école", r.status_code == 200, r.text[:300])
    after = as_(teacher).get(f"{BASE}/register/{sec}?month={d1:%Y-%m}").json()
    left = next(p for p in after["pupils"] if p["student_id"] == P[3])
    check("abandon du mois : sa ligne le dit, il n’est plus compté", left["left"] == {"day": d1.isoformat(), "why": "Abandon"} and after["not_counted"] == 1
          and after["figures"]["average_enrolled"] == 3 and all(x is None for x, c in zip(left["marks"], after["columns"]) if c["day"] >= d1.isoformat()), left)
    check("il n’est plus sur la liste d’appel", P[3] not in {x["student_id"] for x in as_(teacher).get(f"{BASE}/class/{sec}").json()["pupils"]})
    late_one = str(D.pupil(A, "SECONDAIRE", "NOUVEAU")[0]); sql("UPDATE enrollments SET enrolled_on=:d WHERE student_id=:i", d=d1, i=late_one)
    now = as_(teacher).get(f"{BASE}/register/{sec}?month={d1:%Y-%m}").json()
    line = next(p for p in now["pupils"] if p["student_id"] == late_one)
    earlier = sum(1 for c in now["columns"] if c["day"] < d1.isoformat())
    check("arrivé dans le mois : jours d’avant vides dans le registre, absents dans le calcul", line["marks"] == [None] * len(now["columns"]) and line["absent"] == len(now["columns"])
          and (line["arrived"] == d1.isoformat() or d1.day == 1) and now["before_arrival"] == earlier, line)
    # a second class of the same section: one pupil moves there on d1, by the screen of the school
    other = str(uuid.uuid4())
    sql("""INSERT INTO school_classes SELECT (jsonb_populate_record(c,jsonb_build_object('id',CAST(:n AS text),'code','AUTRE-1','label','Autre classe','reference_code',NULL))).* FROM school_classes c WHERE c.id=:c""", n=other, c=str(sec))
    sql("""INSERT INTO class_assignments(school_id,student_id,enrollment_id,class_id,effective_from,reason)
           SELECT school_id,student_id,id,class_id,enrolled_on,'ENROLLMENT' FROM enrollments WHERE student_id=:i""", i=P[2])
    seen_before = next(p for p in as_(teacher).get(f"{BASE}/register/{sec}?month={d1:%Y-%m}").json()["pupils"] if p["student_id"] == P[2])
    for c in now["columns"]:                                                    # the new class had its calls the same days
        sql("INSERT INTO attendance_rolls(school_id,academic_year_id,class_id,day,moment,taken_by,taken_at) VALUES(:s,:y,:c,:d,:m,:u,now())",
            s=A["id"], y=A["year"], c=other, d=c["day"], m=c["moment"], u=str(teacher.user_id))
    mover = actor_for("ADMIN_SYSTEME_ECOLE", A["id"], extra={"students.class.change"})
    r = as_(mover).post(f"/api/v1/schooling/students/{P[2]}/class-change", headers=key(), json={"class_id": other, "effective_date": d1.isoformat(), "reason": "Change d’option"})
    check("un changement de classe est déclaré par l’écran de l’école", r.status_code == 200, r.text[:300])
    old = as_(head).get(f"{BASE}/register/{sec}?month={d1:%Y-%m}").json(); line = next(p for p in old["pupils"] if p["student_id"] == P[2])
    check("ancienne classe : ses pointages restent, il n’est plus compté", line["left"] == {"day": d1.isoformat(), "why": "Changé de classe"}
          and all(x == y for x, y, c in zip(line["marks"], seen_before["marks"], old["columns"]) if c["day"] < d1.isoformat()) and line["called"] == 0, line)
    new = as_(head).get(f"{BASE}/register/{other}?month={d1:%Y-%m}").json(); line = next(p for p in new["pupils"] if p["student_id"] == P[2])
    check("nouvelle classe : compté tout le mois avec ce que l’ancienne avait noté", (line["present"], line["absent"]) == (seen_before["present"], seen_before["absent"])
          and new["before_arrival"] == 0 and line["marks"] == [None] * len(new["columns"]) and new["figures"]["present"] == line["present"], (line, seen_before))
    now = as_(head).get(f"{BASE}/register/{sec}?month={d1:%Y-%m}").json()
    check("le total des présences de chaque élève égale la formule", sum(p["present"] for p in now["pupils"]) == now["figures"]["present"], now["figures"])
    check("il reste lisible dans l’appel de ce jour-là", any(x.get("left") for x in as_(teacher).get(f"{BASE}/class/{sec}?day={d1}").json()["pupils"]))
    as_(head).post(BASE + "/settings/days-off", json={"label": "Journée fermée", "starts_on": d1.isoformat(), "ends_on": d1.isoformat()})
    closed = as_(teacher).get(f"{BASE}/register/{sec}?month={d1:%Y-%m}").json()
    check("un jour fermé après coup sort des moyennes", closed["year"]["rolls"] == 2, closed["year"])
    gone = as_(head).get(BASE + "/settings").json()["days_off"][-1]
    back_open = as_(head).post(f"{BASE}/settings/days-off/{gone['id']}/withdraw")
    check("congé retiré : le jour revient", back_open.status_code == 200 and as_(teacher).get(f"{BASE}/register/{sec}?month={d1:%Y-%m}").json()["year"]["rolls"] == 3)

    print("\n-- justifier une absence")
    excuse = lambda actor, pupil, a, b, reason="SICK", note="", h=None: as_(actor).post(BASE + "/excuses", headers=h or key(), json={                      # noqa: E731
        "class_id": str(sec), "student_id": pupil, "starts_on": a.isoformat(), "ends_on": b.isoformat(), "reason": reason, "note": note})
    k = key()
    r = excuse(teacher, P[1], d2, d1, note="billet du médecin", h=k), excuse(teacher, P[1], d2, d1, note="billet du médecin", h=k)
    check("le titulaire justifie, une seule fois", [x.status_code for x in r] == [201, 201] and one("SELECT count(*) FROM attendance_excuses")[0] >= 1 and r[0].json() == r[1].json(), r[0].text[:200])
    who = {p["student_id"]: p for c in as_(head).get(f"{BASE}/report?since={d2}&until={d1}").json()["classes"] for p in c["pupils"]}[P[1]]
    check("la direction lit le motif au jour de l’absence", who["justified"] == {d2.isoformat(): "Maladie (billet du médecin)"}, who)
    row = next(p for p in as_(teacher).get(f"{BASE}/register/{sec}?month={d2:%Y-%m}").json()["pupils"] if p["student_id"] == P[1])
    check("le registre montre l’absence justifiée ; elle reste une absence", "JUSTIFIED" in row["marks"] and row["absent"] == 1, row)
    check("le directeur de discipline justifie aussi ; le promoteur non", excuse(director, P[0], d1, d1, "FAMILY").status_code == 201 and excuse(boss, P[0], d1, d1).status_code == 403)
    check("un autre motif doit être écrit", excuse(teacher, P[0], d1, d1, "OTHER").status_code == 422)
    gone = as_(teacher).post(f"{BASE}/excuses/{r[0].json()['id']}/withdraw", json={"class_id": str(sec), "student_id": P[1]})
    check("une justification notée par erreur se retire", gone.status_code == 200 and P[1] not in as_(teacher).get(f"{BASE}/class/{sec}?day={d2}").json()["excused"], gone.text[:200])

    print("\n-- le titulaire est absent")
    sub, office, chief = actor_for("ENSEIGNANT", A["id"]), actor_for("PREFET_ETUDES", A["id"]), actor_for("DIRECTION_SECTION", A["id"], scope=("SECTION", "PRIMAIRE"))
    for a in (sub, teacher):
        role = one("INSERT INTO rbac_assignments(user_id,role_id,school_id,membership_id,active,reason) SELECT :u,id,:s,:m,true,'essai' FROM rbac_roles WHERE code='ENSEIGNANT' AND school_id IS NULL RETURNING id",
                   u=a.user_id, s=A["id"], m=a.membership_id)[0]
        sql("INSERT INTO rbac_assignment_scopes(assignment_id,scope_type,scope_value) VALUES(:a,'SCHOOL',NULL)", a=role)
    cover = lambda actor, who, cls=sec, a=d1, b=TODAY: as_(actor).post(BASE + "/covers", json={                                                       # noqa: E731
        "class_id": str(cls), "membership_id": str(who.membership_id), "starts_on": a.isoformat(), "ends_on": b.isoformat()})
    people = as_(office).get(BASE + "/callers").json()["people"]
    check("la direction voit qui peut remplacer", {str(sub.membership_id), str(teacher.membership_id)} <= {p["membership_id"] for p in people}, people)
    check("un enseignant ne choisit pas le remplaçant", cover(teacher, sub).status_code == 403 and as_(teacher).get(BASE + "/callers").status_code == 403)
    check("un caissier ne peut pas être remplaçant", cover(office, actor_for("CAISSIER", A["id"])).status_code == 422)
    r = cover(office, sub)
    mine = as_(sub).get(f"{BASE}/day?day={d1}").json()["classes"]
    check("le remplaçant voit la classe et peut faire l’appel", r.status_code == 201 and [c["class_id"] for c in mine] == [str(sec)] and mine[0]["may_call"] and mine[0]["cover"]["mine"], r.text[:200])
    check("il corrige l’appel ; pas avant son remplacement", fix(sub, P[2], "PRESENT", "Erreur").status_code == 201 and as_(sub).get(f"{BASE}/class/{sec}?day={d2}").status_code == 404)
    v = mine[0]["cover"]["id"]
    check("remplacement retiré : il ne voit plus rien", as_(head).post(f"{BASE}/covers/{v}/withdraw", json={"class_id": str(sec)}).status_code == 200
          and as_(sub).get(f"{BASE}/day?day={d1}").json()["classes"] == [])
    check("le directeur du primaire fait l’appel du primaire, pas du secondaire", call(chief, pri, d2, [kid]).status_code == 201 and call(chief, sec, back(3), P).status_code == 404)

    print("\n-- élèves à suivre, famille contactée, registre en PDF")
    delta = str(D.pupil(A, "SECONDAIRE", "DELTA", phone="0991234567")[0])
    sql("UPDATE enrollments SET enrolled_on=:d WHERE student_id=:p", d=TODAY - timedelta(days=120), p=delta)
    sql("""INSERT INTO attendance_marks(roll_id,school_id,student_id,status) SELECT id,school_id,:p,'ABSENT' FROM attendance_rolls WHERE class_id=:c""", p=delta, c=sec)
    line = lambda who: next((i for i in as_(who).get(BASE + "/watch").json()["items"] if i["student_id"] == delta), None)          # noqa: E731
    w = line(director)
    check("absent plusieurs jours de suite : à suivre, avec la lettre prête", bool(w) and w["signs"][0]["code"] == "IN_A_ROW" and w["to_contact"] and w["may_contact"] and "DELTA" in w["message"]["letter"] and w["family"]["phone"] == "0991234567", w)
    t = line(teacher)
    check("le titulaire voit son élève, sans téléphone ni lettre, et peut justifier", bool(t) and not t["may_contact"] and t["family"] is None and t["message"] is None and t["justify"], t)
    check("le promoteur lit, sans téléphone", bool(line(boss)) and line(boss)["family"] is None and not line(boss)["may_contact"])
    check("le directeur du primaire ne le voit pas", line(chief) is None)
    tell = lambda who, h=None, how="CALL": as_(who).post(BASE + "/contacts", headers=h or key(), json={"class_id": str(sec), "student_id": delta, "how": how, "note": "Sa mère ne savait pas"})          # noqa: E731
    check("le titulaire et le promoteur ne notent pas un contact (403)", tell(teacher).status_code == 403 and tell(boss).status_code == 403)
    check("moyen inconnu : refusé ; autre section : introuvable", tell(director, how="PIGEON").status_code == 422 and tell(chief).status_code in (403, 404))
    k = key()
    r = tell(director, k), tell(director, k)
    check("famille contactée : notée une seule fois, même envoyée deux fois", [x.status_code for x in r] == [201, 201] and one("SELECT count(*) FROM attendance_family_contacts WHERE student_id=:p", p=delta)[0] == 1, [x.text[:150] for x in r])
    w = line(head)
    check("la famille n’est plus à contacter ; on lit qui, quand et la réponse", not w["to_contact"] and w["contact"]["how"] == "Appelée" and w["contact"]["by"] and w["contact"]["note"] == "Sa mère ne savait pas", w)
    pdf = as_(teacher).get(f"{BASE}/register/{sec}/pdf?month={d1:%Y-%m}")
    check("le registre du mois s’imprime", pdf.status_code == 200 and pdf.content[:5] == b"%PDF-", pdf.text[:200])
    check("le registre d’une autre classe : introuvable", as_(teacher).get(f"{BASE}/register/{pri}/pdf?month={d1:%Y-%m}").status_code == 404)

    print("\n-- vu par son organisation")
    organisation(A, B, head, d1)

    print("\n-- autre école, base")
    alien = actor_for("DIRECTEUR_ETUDES", B["id"])
    check("une autre école ne voit et ne fait rien ici", as_(alien).get(f"{BASE}/class/{sec}").status_code == 404 and call(alien, sec, d1, P).status_code == 404
          and as_(alien).get(BASE + "/settings").json()["days_off"] == [])
    check("ni élève à suivre, ni contact", as_(alien).get(BASE + "/watch").json()["items"] == [] and tell(alien).status_code == 404)
    rights = {r[0] for r in sql("SELECT privilege_type FROM information_schema.role_table_grants WHERE table_name IN ('attendance_rolls','attendance_corrections','attendance_family_contacts') AND grantee='edusync_tenant'")}
    check("la base interdit d’effacer un appel ou une correction", rights == {"SELECT", "INSERT"}, rights)


def organisation(A: dict, B: dict, head, day: date) -> None:
    """The month seen by the organisation, against the school's own report of the same days, with one and with two calls a day."""
    from edusync.adapters.organisation_roll_calls_read_model import PostgresSchoolRollCalls
    from edusync.modules.organisations.domain.attendance import NO_CALL, NO_CLASS, Attendance, Month
    read = lambda month: PostgresSchoolRollCalls(H.APP.state.services.tenant_db).of([{"id": s["id"], "name": s["tag"] if "tag" in s else "École"} for s in (A, B)], month)      # noqa: E731
    chosen = as_(head).get(BASE + "/settings").json()
    for twice in ([], ["PRIMAIRE"]):
        as_(head).put(BASE + "/settings", json={"saturday": chosen["saturday"], "twice": twice})
        month = Month.of(f"{day:%Y-%m}", TODAY)
        own = as_(head).get(f"{BASE}/report?since={month.first}&until={month.last}").json()["summary"]
        mine, other = read(month)
        t = Attendance((mine, other)).total
        check(f"mêmes chiffres que le rapport de l’école ({2 if twice else 1} appel par jour au primaire)", own["absent"] > 0 and (t.tally.rolls, t.tally.called, t.tally.absent, t.tally.late, t.missing, t.unjustified)
              == tuple(own[k] for k in ("rolls", "called", "absent", "late", "missing_calls", "unjustified")) and t.absence_rate == own["absence_rate"], (t, own))
        check("l’école sans appel est nommée à part", other.state in (NO_CALL, NO_CLASS), other)
    as_(head).put(BASE + "/settings", json={"saturday": chosen["saturday"], "twice": chosen["twice"]})


def main() -> int:
    run(school("A"), school("B"))
    H.CLIENT.__exit__(None, None, None)
    fails = [r for r in H.RESULTS if r[0] == "FAIL"]
    print(f"\n{len(H.RESULTS) - len(fails)}/{len(H.RESULTS)} PASS · {len(fails)} FAIL")
    return 1 if fails else 0


if __name__ == "__main__":
    raise SystemExit(main())
