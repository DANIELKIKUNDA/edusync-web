"""V2 lot 4a — results of a class and the « FICHE DES POINTS » — real HTTP + real PostgreSQL (owner, 2026-11-22).

Parent project rules: totals computed; a missing mark (never typed, or « a ») makes the pupil NON CLASSÉ with the
missing courses as motive; an abandon is counted apart, out of the ranking; a transferred pupil is no longer in the
class; same total → same place; success from 50 %; statistics by sex. Readers: the direction and the titular only.
« d » (dispensé) no longer exists. The printable sheet is the validated paper model, whole year, computed totals.

    python tools/local/isolated_db.py env <db> -- ../.venv/Scripts/python.exe ../tools/ci/pedagogy_results_postgres_integration.py
"""
from __future__ import annotations

import io
from datetime import timedelta
import sys
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from three_roles_postgres_integration import CLIENT, RESULTS, actor_for, as_, check, one, school, sql  # noqa: E402
from pedagogy_grades_postgres_integration import cell  # noqa: E402
from pedagogy_referential_postgres_integration import grant_pedagogy, school_class  # noqa: E402
from pedagogy_teachers_postgres_integration import with_role  # noqa: E402

COLS = ("max_p1", "max_p2", "max_ex1", "max_p3", "max_p4", "max_ex2")
CODES = ("P1", "P2", "EX1", "P3", "P4", "EX2")


def pupil(A: dict, class_id, last: str, gender: str | None, status: str = "ACTIVE") -> str:
    sid, fam = uuid.uuid4(), uuid.uuid4()
    sql("INSERT INTO families(id,school_id,code,display_name) VALUES(:i,:s,:c,'Famille')", i=fam, s=A["id"], c=f"F-{fam.hex[:8]}")
    sql("""INSERT INTO students(id,school_id,family_id,matricule,last_name,middle_name,first_name,gender,status) VALUES(:i,:s,:f,:m,:l,'TEST','Ada',:g,:st)""",
        i=sid, s=A["id"], f=fam, m=f"M-{sid.hex[:10]}", l=last, g=gender, st=status)
    sql("INSERT INTO enrollments(id,school_id,student_id,academic_year_id,class_id) VALUES(:i,:s,:st,:y,:c)", i=uuid.uuid4(), s=A["id"], st=sid, y=A["year"], c=class_id)
    return str(sid)


def run() -> None:
    print("\n== V2 lot 4a — résultats de classe, non classés, abandons, fiche des points (22/11/2026)")
    A = school("A")
    grant_pedagogy(A["id"])
    prefet = with_role("PREFET_ETUDES", A)
    h1 = school_class(A, "SECONDAIRE", "1re CG A", "H1", "CG")
    as_(prefet).post("/api/v1/pedagogy/class-links/accept-suggestions")
    as_(prefet).post("/api/v1/pedagogy/programmes/adopt-official", json={})
    for cal in as_(prefet).get("/api/v1/pedagogy/calendars").json()["calendars"]:
        as_(prefet).put(f"/api/v1/pedagogy/calendars/{cal['structure']}", json={"periods": [{k: p[k] for k in ("code", "starts_on", "ends_on")} for p in cal["periods"]]})
        as_(prefet).post(f"/api/v1/pedagogy/calendars/{cal['structure']}/validate")
    titular, other = with_role("ENSEIGNANT", A), with_role("ENSEIGNANT", A)
    as_(prefet).put(f"/api/v1/pedagogy/teaching/{h1}/titular", json={"membership_id": str(titular.membership_id)})
    as_(prefet).put(f"/api/v1/pedagogy/teaching/{h1}/courses/FRANCAIS", json={"membership_id": str(titular.membership_id)})
    amani, bahati, ciza = pupil(A, h1, "AMANI", "F"), pupil(A, h1, "BAHATI", "M"), pupil(A, h1, "CIZA", "M")
    dunia = pupil(A, h1, "DUNIA", "F")
    gone = pupil(A, h1, "DEPART", "F", "ABANDON")
    moved = pupil(A, h1, "MUTE", "M", "TRANSFERRED")
    lines = sql_all(A, h1)
    check("la classe a un programme officiel en service (cours calculables avec P1)", len(lines) >= 5, len(lines))
    # P1 marks straight in the table (the entry screens are proven by the lot 3b test)
    for sid, share in ((amani, .8), (bahati, .6), (ciza, .6), (dunia, .3), (gone, .9), (moved, .9)):
        for code, label, mx in lines:
            if sid == bahati and code == lines[0][0]:
                continue                                                              # one mark never typed
            sql("""INSERT INTO pedagogy_grades(school_id,academic_year_id,class_id,student_id,course_code,period_code,status,value,max_value,entered_by)
                VALUES(:s,:y,:c,:st,:k,'P1','NOTE',:v,:mx,:m)""", s=A["id"], y=A["year"], c=h1, st=sid, k=code, v=int(mx * share), mx=mx, m=titular.membership_id)
    sql("UPDATE pedagogy_grades SET status='ABSENT', value=NULL WHERE student_id=:s AND course_code=:k AND period_code='P1'", s=ciza, k=lines[1][0])

    r = as_(prefet).get(f"/api/v1/pedagogy/results/class?class_id={h1}&column=P1")
    res = r.json() if r.status_code == 200 else {}
    rows = {x["name"].split()[0]: x for x in res.get("results", [])}
    check("résultats 1re période : la direction les consulte", r.status_code == 200 and res["column"]["label"] == "1re période", r.text[:200])
    check("classés d'abord, par total : AMANI 1re, DUNIA 2e",
          rows.get("AMANI", {}).get("place") == 1 and rows.get("DUNIA", {}).get("place") == 2 and rows["AMANI"]["status"] == "CLASSE", list(rows)[:6])
    check("une cote jamais saisie : BAHATI non classé, le cours manquant en motif",
          rows.get("BAHATI", {}).get("status") == "NON_CLASSE" and lines[0][1] in rows["BAHATI"]["motive"], rows.get("BAHATI"))
    check("« a » (absent) compte comme cote manquante : CIZA non classé",
          rows.get("CIZA", {}).get("status") == "NON_CLASSE" and rows["CIZA"]["missing"] == [lines[1][1]], rows.get("CIZA"))
    check("abandon : compté à part, hors classement, jamais parmi les non classés",
          rows.get("DEPART", {}).get("status") == "ABANDON" and rows["DEPART"]["place"] is None)
    check("élève muté : n'est plus dans la classe", "MUTE" not in rows)
    check("pourcentage avec une décimale et une virgule ; application déduite (mention)",
          "," in rows["AMANI"]["percent"] and rows["AMANI"]["application"] in ("E", "TB", "B"), rows["AMANI"])
    check("échec sous 50 % : DUNIA classée mais en échec", rows["DUNIA"]["success"] is False and rows["AMANI"]["success"] is True)
    st = res["statistics"]
    check("statistiques : 5 inscrits (3 F, 2 G), 1 abandon, 4 participants, 2 non classés, 1 réussite, 1 échec",
          st["inscrits"]["T"] == 5 and st["inscrits"]["F"] == 3 and st["inscrits"]["G"] == 2 and st["abandons"]["T"] == 1
          and st["participants"]["T"] == 4 and st["non_classes"]["T"] == 2 and st["reussite"]["T"] == 1 and st["echec"]["T"] == 1, st)
    check("le titulaire de la classe consulte les résultats", as_(titular).get(f"/api/v1/pedagogy/results/class?class_id={h1}&column=P1").status_code == 200)
    check("un autre enseignant ne les consulte pas", as_(other).get(f"/api/v1/pedagogy/results/class?class_id={h1}&column=P1").status_code == 403)
    check("une autre école ne les voit pas", as_(with_role("PREFET_ETUDES", school("B"))).get(f"/api/v1/pedagogy/results/class?class_id={h1}&column=P1").status_code in (403, 404))
    check("colonne inconnue (P5 au secondaire) : refusée", as_(prefet).get(f"/api/v1/pedagogy/results/class?class_id={h1}&column=P5").status_code == 422)
    r = as_(prefet).get(f"/api/v1/pedagogy/results/class?class_id={h1}&column=TOT_S1")
    check("1er semestre : sans P2 ni examen, personne n'est classé", r.status_code == 200 and all(x["status"] != "CLASSE" for x in r.json()["results"]))

    official_bulletins(A, prefet, titular, other, h1, {"AMANI": amani, "BAHATI": bahati})
    primary_bulletins(A, prefet, "PRIMAIRE", "1re A", "P1", "1PR", "ILUNGA", "DEGRE ELEMENTAIRE")
    primary_bulletins(A, prefet, "SECONDAIRE", "7e A", "S7", "7EB", "MUKENDI", "CYCLE TERMINAL")
    sheet = as_(titular).get(f"/api/v1/pedagogy/grades/sheet?class_id={h1}&course_code=FRANCAIS").json()
    r = cell(titular, h1, "FRANCAIS", sheet["period"]["code"], amani, "d")
    check("« d » (dispensé) n'existe plus : refusé avec un message clair", r.status_code == 422 and "absent" in r.text, r.text[:160])
    r = as_(titular).get(f"/api/v1/pedagogy/grades/sheet.pdf?class_id={h1}&course_code=FRANCAIS&with_marks=true")
    check("fiche des points : un vrai PDF", r.status_code == 200 and r.content[:5] == b"%PDF-", r.status_code)
    try:
        from pypdf import PdfReader
        txt = "".join(p.extract_text() for p in PdfReader(io.BytesIO(r.content)).pages)
        check("fiche des points : le modèle validé (MAXIMA, TG, titulaire, section), élèves présents seulement",
              all(w in txt for w in ("FICHE DES POINTS", "MAXIMA", "NOMS POST-NOMS ET PRENOM", "TITULAIRE :", "SECONDAIRE", "TG", "AMANI"))
              and "DEPART" not in txt and "MUTE" not in txt, txt[:200])
    except ImportError:
        pass
    late_pupil(A, prefet, titular, h1, lines)
    proclaim_flow(A, prefet, titular, other, h1, lines)
    e13_flow(A, prefet, titular, other, h1)
    deliberation_flow(A, prefet, titular, other)


def deliberation_flow(A: dict, prefet, titular, other) -> None:
    """First deliberation (owner 2026-11-27): criteria of the school / class, a side-effect free preview, validation (marks
    moved, traced), never above those who had succeeded, cancellation."""
    c2 = school_class(A, "SECONDAIRE", "2e CG", "H2", "CG")
    as_(prefet).post("/api/v1/pedagogy/class-links/accept-suggestions")
    as_(prefet).post("/api/v1/pedagogy/programmes/adopt-official", json={})
    as_(prefet).put(f"/api/v1/pedagogy/teaching/{c2}/titular", json={"membership_id": str(titular.membership_id)})
    kids = {n: pupil(A, c2, n, g) for n, g in (("ATOU", "F"), ("BOLA", "M"), ("CIBU", "F"), ("DIKA", "M"))}
    ratio = {"ATOU": .62, "BOLA": .48, "CIBU": .47, "DIKA": .30}
    from three_roles_postgres_integration import ENGINE, text
    with ENGINE.begin() as c:
        lines = c.execute(text("""SELECT l.course_code,l.calculable,l.max_p1,l.max_p2,l.max_ex1,l.max_p3,l.max_p4,l.max_ex2 FROM pedagogy_programme_lines l
            JOIN pedagogy_programmes p ON p.id=l.programme_id JOIN pedagogy_class_links lk ON lk.ref_class_code=p.ref_class_code AND lk.school_id=p.school_id
            WHERE lk.class_id=:c AND p.status='VALIDATED' AND l.taught"""), {"c": str(c2)}).mappings().all()
    for name, sid in kids.items():
        for k, line in enumerate(lines):
            r = ratio[name] - (.12 if k == 0 and name in ("BOLA", "CIBU") else 0)          # one weak course for the raised ones
            for per, col in (("P1", "max_p1"), ("P2", "max_p2"), ("EX1", "max_ex1"), ("P3", "max_p3"), ("P4", "max_p4"), ("EX2", "max_ex2")):
                if line[col]:
                    sql("""INSERT INTO pedagogy_grades(school_id,academic_year_id,class_id,student_id,course_code,period_code,status,value,max_value)
                        VALUES(:s,:y,:c,:st,:k,:p,'NOTE',:v,:mx)""", s=A["id"], y=A["year"], c=c2, st=sid, k=line["course_code"], p=per,
                        v=min(int(line[col]), round(int(line[col]) * r)), mx=line[col])
    crit = as_(titular).get(f"/api/v1/pedagogy/deliberations/criteria?class_id={c2}").json()
    check("critères : par défaut 50 % tant que l'école n'a rien fixé ; repêchage possible en 2e", crit.get("source") == "DEFAULT" and crit.get("repechage") is True, crit)
    body = {"class_id": str(c2), "scope": "CLASS", "deliberate_from": 45, "success": 50, "light_margin": 10}
    check("un autre enseignant ne fixe pas les critères", as_(other).put("/api/v1/pedagogy/deliberations/criteria", json=body).status_code == 403)
    check("le titulaire ne fixe pas ceux de toute l'école", as_(titular).put("/api/v1/pedagogy/deliberations/criteria", json={**body, "scope": "SCHOOL"}).status_code == 403)
    check("le préfet fixe ceux de toute l'école", as_(prefet).put("/api/v1/pedagogy/deliberations/criteria", json={**body, "scope": "SCHOOL", "deliberate_from": 47}).status_code == 200)
    r = as_(titular).put("/api/v1/pedagogy/deliberations/criteria", json=body)
    check("le titulaire fixe ceux de sa classe (45 %) : la classe passe avant l'école", r.status_code == 200 and r.json()["source"] == "CLASS"
          and r.json()["deliberate_from"] == 45, r.text[:200])
    before = one("SELECT count(*), coalesce(sum(value),0) FROM pedagogy_grades WHERE class_id=:c", c=c2)
    pv = as_(titular).get(f"/api/v1/pedagogy/deliberations/preview?class_id={c2}").json()
    after_preview = one("SELECT count(*), coalesce(sum(value),0) FROM pedagogy_grades WHERE class_id=:c", c=c2)
    props = {p["name"].split()[0]: p for p in pv.get("pupils", [])}
    check("aperçu sans effet : rien n'est écrit", tuple(before) == tuple(after_preview))
    check("aperçu : 2 relevés (47 et 48 %), le faible non délibéré, résumé chiffré",
          pv["summary"]["releves"] == 2 and props["DIKA"]["decision"] == "NON_DELIBERE" and props["BOLA"]["moves"], pv.get("summary"))
    r = as_(titular).post("/api/v1/pedagogy/deliberations/apply", json={"class_id": str(c2), "overrides": [
        {"student_id": kids["DIKA"], "decision": "ECHEC", "motive": "Décision du conseil de classe"}]})
    check("délibération validée par le titulaire, une décision changée avec motif", r.status_code == 200 and
          next(p for p in r.json()["pupils"] if p["student_id"] == kids["DIKA"])["decision"] == "ECHEC", r.text[:200])
    did = r.json().get("id")
    tg = {x["student_id"]: x for x in as_(prefet).get(f"/api/v1/pedagogy/results/class?class_id={c2}&column=TG").json()["results"]}
    pct = lambda k: float(tg[kids[k]]["percent"].replace(",", "."))
    check("les relevés atteignent 50 % sans dépasser l'élève qui avait réussi, dans leur ordre",
          pct("BOLA") >= 50 and pct("CIBU") >= 50 and tg[kids["BOLA"]]["total"] <= tg[kids["ATOU"]]["total"]
          and tg[kids["BOLA"]]["total"] >= tg[kids["CIBU"]]["total"], {k: tg[v]["percent"] for k, v in kids.items()})
    src = one("SELECT count(*) FROM pedagogy_grade_history h JOIN pedagogy_grades g ON g.id=h.grade_id WHERE g.class_id=:c AND h.source='DELIBERATION'", c=c2)[0]
    check("chaque cote déplacée est tracée (origine DELIBERATION)", src > 0, src)
    check("valider deux fois : refusé", as_(titular).post("/api/v1/pedagogy/deliberations/apply", json={"class_id": str(c2)}).status_code == 409)
    r = as_(titular).post(f"/api/v1/pedagogy/deliberations/{did}/cancel")
    restored = one("SELECT count(*), coalesce(sum(value),0) FROM pedagogy_grades WHERE class_id=:c", c=c2)
    check("annuler : les cotes d'avant reviennent exactement", r.status_code == 200 and tuple(restored) == tuple(before), (tuple(before), tuple(restored)))
    # the school's financial rule (owner 2026-11-28): ATOU succeeded, but owes fees overdue → repêchage in 2 main courses
    enr = one("SELECT id FROM enrollments WHERE student_id=:st AND class_id=:c", st=kids["ATOU"], c=c2)[0]
    sql("""INSERT INTO finance_charges(id,school_id,enrollment_id,label,currency,net_amount,paid_amount,due_date)
        VALUES(:i,:s,:e,'Minerval','CDF',50000,10000,CURRENT_DATE - 10)""", i=uuid.uuid4(), s=A["id"], e=enr)
    props = {p["name"].split()[0]: p for p in as_(titular).get(f"/api/v1/pedagogy/deliberations/preview?class_id={c2}").json()["pupils"]}
    check("règle non imposée par l'école : la dette ne change rien à la délibération", props["ATOU"]["decision"] == "REUSSITE", props["ATOU"]["decision"])
    r = as_(titular).put("/api/v1/pedagogy/deliberations/criteria", json={**body, "financial_courses": 2})
    check("le titulaire impose la règle financière (2 grands cours) ; 4 refusé", r.status_code == 200 and r.json()["financial_courses"] == 2
          and as_(titular).put("/api/v1/pedagogy/deliberations/criteria", json={**body, "financial_courses": 4}).status_code == 422, r.text[:200])
    pv = as_(titular).get(f"/api/v1/pedagogy/deliberations/preview?class_id={c2}").json()
    props = {p["name"].split()[0]: p for p in pv["pupils"]}
    check("règle financière : l'élève qui a réussi avec des frais en retard sort au repêchage dans 2 cours, sans montant affiché",
          props["ATOU"]["decision"] == "REPECHAGE" and props["ATOU"]["financial"] and len(props["ATOU"]["repechage"]) == 2
          and pv["summary"]["financial"] == 1 and "50000" not in str(pv), props["ATOU"])
    sql("UPDATE finance_charges SET paid_amount=net_amount WHERE enrollment_id=:e", e=enr)
    props = {p["name"].split()[0]: p for p in as_(titular).get(f"/api/v1/pedagogy/deliberations/preview?class_id={c2}").json()["pupils"]}
    check("frais payés : il retrouve sa réussite", props["ATOU"]["decision"] == "REUSSITE" and not props["ATOU"]["financial"], props["ATOU"]["decision"])
    second_flow(A, prefet, titular, other, c2, kids, lines, enr)


def second_flow(A: dict, prefet, titular, other, c2, kids: dict, lines, enr) -> None:
    """Repêchage in % by the teacher of the course, then the second deliberation (law: < 50 % = échec; the financial rule:
    the pupil succeeds, his marks do not count), then the bulletin: « repêchage en … », the %, passe / double struck."""
    from pypdf import PdfReader
    code0, code1 = [line["course_code"] for line in lines if line["calculable"]][:2]
    label = {r[0]: r[1] for r in [one("SELECT code,label FROM ref_courses WHERE code=:k", k=k) for k in (code0, code1)]}
    as_(prefet).put(f"/api/v1/pedagogy/teaching/{c2}/courses/{code0}", json={"membership_id": str(other.membership_id)})
    sql("UPDATE finance_charges SET paid_amount=10000 WHERE enrollment_id=:e", e=enr)          # ATOU owes again: financial rule
    check("repêchage : rien à encoder avant la 1re délibération",
          as_(titular).put("/api/v1/pedagogy/deliberations/repechage", json={"class_id": str(c2), "student_id": kids["BOLA"], "course_code": code0,
                                                                            "percent": 60}).status_code == 409)
    r = as_(titular).post("/api/v1/pedagogy/deliberations/apply", json={"class_id": str(c2), "overrides": [
        {"student_id": kids["BOLA"], "decision": "REPECHAGE", "repechage": [label[code0], label[code1]], "motive": "Conseil de classe : deux cours"},
        {"student_id": kids["CIBU"], "decision": "REPECHAGE", "repechage": [label[code0]], "motive": "Conseil de classe : un cours"},
        {"student_id": kids["DIKA"], "decision": "ECHEC", "motive": "Décision du conseil de classe"}]})
    check("1re délibération : deux repêchages décidés, un repêchage par la règle financière", r.status_code == 200
          and next(p for p in r.json()["pupils"] if p["student_id"] == kids["ATOU"])["financial"], r.text[:200])
    mine = as_(other).get(f"/api/v1/pedagogy/deliberations/repechage?class_id={c2}").json()
    names = {p["name"].split()[0]: p for p in mine["pupils"]}
    check("l'enseignant du cours voit ses élèves au repêchage, seulement dans son cours",
          {"BOLA", "CIBU"} <= set(names) and all(c["code"] == code0 for p in mine["pupils"] for c in p["courses"]), mine.get("pupils"))
    put = lambda who, st, k, pc: as_(who).put("/api/v1/pedagogy/deliberations/repechage",
                                               json={"class_id": str(c2), "student_id": kids[st], "course_code": k, "percent": pc})
    check("il n'encode pas le repêchage d'un autre cours", put(other, "BOLA", code1, 80).status_code == 403)
    check("ni un cours où l'élève n'a pas de repêchage", put(titular, "CIBU", code1, 80).status_code == 422)
    check("ni plus de 100 %", put(other, "BOLA", code0, 101).status_code == 422)
    check("l'enseignant encode ses % (70 et 49)", put(other, "BOLA", code0, 70).status_code == 200 and put(other, "CIBU", code0, 49).status_code == 200)
    todo = as_(other).get("/api/v1/pedagogy/deliberations/repechage/mine").json()["items"]
    check("sa liste « repêchages à encoder » montre la classe et ce qui manque", any(i["class_id"] == str(c2) and i["course_code"] == code0 for i in todo), todo)
    check("la 2e délibération : réservée au titulaire et à la direction", as_(other).get(f"/api/v1/pedagogy/deliberations/second?class_id={c2}").status_code == 403)
    sec = as_(titular).get(f"/api/v1/pedagogy/deliberations/second?class_id={c2}").json()
    d = {p["name"].split()[0]: p["decision"] for p in sec["pupils"]}
    check("2e délibération : un % manque encore → en attente", d.get("BOLA") == "EN_ATTENTE" and d.get("CIBU") == "A_ECHOUE" and d.get("ATOU") == "A_REUSSI", d)
    check("valider avec un % manquant : refusé", as_(titular).post("/api/v1/pedagogy/deliberations/second/apply", json={"class_id": str(c2)}).status_code == 409)
    put(titular, "BOLA", code1, 80)
    r = as_(titular).post("/api/v1/pedagogy/deliberations/second/apply", json={"class_id": str(c2)})
    d = {p["name"].split()[0]: p["decision"] for p in r.json().get("pupils", [])}
    check("2e délibération validée : 70 et 80 → a réussi ; 49 → a échoué (la loi) ; la règle financière → a réussi",
          r.status_code == 200 and d.get("BOLA") == "A_REUSSI" and d.get("CIBU") == "A_ECHOUE" and d.get("ATOU") == "A_REUSSI", r.text[:300])
    check("après la 2e délibération, le % ne change plus", put(other, "BOLA", code0, 90).status_code == 409)
    pdf = as_(titular).get(f"/api/v1/pedagogy/bulletins/class.pdf?class_id={c2}&student_id={kids['CIBU']}")
    txt = " ".join(PdfReader(io.BytesIO(pdf.content)).pages[0].extract_text().split()) if pdf.status_code == 200 else ""   # a long label wraps
    check("bulletin : « examen de repêchage en » le cours, et 49 dans la colonne du repêchage", pdf.status_code == 200 and label[code0] in txt
          and "49" in txt, (label[code0], label[code0] in txt, "49" in txt, txt[txt.find("repêchage en") - 20:][:300]))
    pdf = as_(titular).get(f"/api/v1/pedagogy/bulletins/class.pdf?class_id={c2}&student_id={kids['ATOU']}")
    check("bulletin de l'élève de la règle financière : jamais bloqué pour l'enseignant", pdf.status_code == 200 and pdf.content[:5] == b"%PDF-", pdf.status_code)
    rounds = {r[0]: r[1] for r in one_all("SELECT round,id FROM pedagogy_deliberations WHERE class_id=:c AND status='APPLIED'", c=c2)}
    check("annuler la 1re avant la 2e : refusé", as_(titular).post(f"/api/v1/pedagogy/deliberations/{rounds[1]}/cancel").status_code == 409)
    check("annuler la 2e puis la 1re", as_(titular).post(f"/api/v1/pedagogy/deliberations/{rounds[2]}/cancel").status_code == 200
          and as_(titular).post(f"/api/v1/pedagogy/deliberations/{rounds[1]}/cancel").status_code == 200)


def e13_flow(A: dict, prefet, titular, other, h1) -> None:
    """E13 (owner 2026-11-27): the titular of a 4e fixes each pupil's percentage of the year; every mark of the year is redone
    to give it (profile kept); the fiche E13; the marks before come back when cancelled."""
    from pypdf import PdfReader
    c4 = school_class(A, "SECONDAIRE", "4e CG", "H4", "CG")
    as_(prefet).post("/api/v1/pedagogy/class-links/accept-suggestions")
    as_(prefet).post("/api/v1/pedagogy/programmes/adopt-official", json={})
    as_(prefet).put(f"/api/v1/pedagogy/teaching/{c4}/titular", json={"membership_id": str(titular.membership_id)})
    kids = [pupil(A, c4, n, g) for n, g in (("KASONGO", "M"), ("KALENGA", "F"), ("MWAMBA", "F"))]
    code, _, mx = sql_all(A, c4)[0]
    sql("""INSERT INTO pedagogy_grades(school_id,academic_year_id,class_id,student_id,course_code,period_code,status,value,max_value)
        VALUES(:s,:y,:c,:st,:k,'P1','NOTE',:v,:mx)""", s=A["id"], y=A["year"], c=c4, st=kids[0], k=code, v=mx // 2, mx=mx)
    before = one("SELECT count(*), coalesce(sum(value),0) FROM pedagogy_grades WHERE class_id=:c AND status='NOTE'", c=c4)
    v = as_(titular).get(f"/api/v1/pedagogy/e13?class_id={c4}")
    check("E13 : la 4e montre ses élèves et son maximum général ; le titulaire peut fixer", v.status_code == 200 and v.json()["can_apply"]
          and v.json()["maximum"] > 0 and len(v.json()["pupils"]) == 3, (v.status_code, v.text[:200]))
    check("E13 : pas pour une classe qui n'est pas une 4e", as_(prefet).get(f"/api/v1/pedagogy/e13?class_id={h1}").status_code == 409)
    goal = {kids[0]: 69, kids[1]: 64, kids[2]: 52}
    body = {"class_id": str(c4), "items": [{"student_id": k, "percent": p} for k, p in goal.items()]}
    check("un autre enseignant ne fixe pas les points E13", as_(other).post("/api/v1/pedagogy/e13/apply", json=body).status_code == 403)
    r = as_(titular).post("/api/v1/pedagogy/e13/apply", json=body)
    check("E13 appliqués : toutes les cotes de l'année refaites", r.status_code == 200 and len(r.json()["items"]) == 3, (r.status_code, r.text[:200]))
    tg = {x["student_id"]: x for x in as_(prefet).get(f"/api/v1/pedagogy/results/class?class_id={c4}&column=TG").json()["results"]}
    check("chaque élève a exactement son pourcentage E13 (le % du bulletin s'arrondit au même nombre) et est classé",
          all(tg[k]["status"] == "CLASSE" and round(float(tg[k]["percent"].replace(",", ".")) + 1e-9) == p for k, p in goal.items()),
          {k[:8]: tg[k]["percent"] for k in goal})
    check("l'ordre des places suit les pourcentages", tg[kids[0]]["place"] == 1 and tg[kids[2]]["place"] == 3)
    check("deux fois de suite : refusé (annuler d'abord)", as_(titular).post("/api/v1/pedagogy/e13/apply", json=body).status_code == 409)
    s = as_(prefet).get(f"/api/v1/pedagogy/e13/sheet.pdf?class_id={c4}")
    txt = " ".join(p_.extract_text() for p_ in PdfReader(io.BytesIO(s.content)).pages) if s.status_code == 200 else ""
    check("fiche E13 : maximum général une fois, puis élèves dans l'ordre avec total et pourcentage entier",
          "FICHE E13" in txt and "MAXIMUM GÉNÉRAL" in txt and txt.index("KASONGO") < txt.index("KALENGA") < txt.index("MWAMBA") and "69" in txt, txt[:200])
    # owner 2026-12-14: the « Code du Centre » typed once by the titular; the bulletin's « EXAMEN D'ETAT » frame shows the E13
    check("un autre enseignant ne donne pas le code du centre",
          as_(other).put("/api/v1/pedagogy/e13/centre", json={"class_id": str(c4), "code": "40213"}).status_code == 403)
    r2 = as_(titular).put("/api/v1/pedagogy/e13/centre", json={"class_id": str(c4), "code": " 4021 3 "})
    check("le titulaire tape le code du centre une fois pour la classe", r2.status_code == 200 and r2.json()["centre_code"] == "40213", r2.text[:200])
    check("le code du centre est retenu", as_(prefet).get(f"/api/v1/pedagogy/e13?class_id={c4}").json().get("centre_code") == "40213")
    check("un code avec des signes est refusé",
          as_(titular).put("/api/v1/pedagogy/e13/centre", json={"class_id": str(c4), "code": "40-213"}).status_code == 422)
    b = as_(prefet).get(f"/api/v1/pedagogy/bulletins/class.pdf?class_id={c4}&student_id={kids[0]}")
    bt = PdfReader(io.BytesIO(b.content)).pages[0].extract_text() if b.status_code == 200 else ""
    total = next(i["total"] for i in r.json()["items"] if i["student_id"] == kids[0])
    check("le bulletin de 4e : points E13, maximum général et code du centre dans le cadre « Examen d'État »",
          str(total) in bt and str(r.json()["maximum"]) in bt and all(ch in bt for ch in "40213"), (b.status_code, bt[-300:]))
    src = one("SELECT count(*) FROM pedagogy_grade_history h JOIN pedagogy_grades g ON g.id=h.grade_id WHERE g.class_id=:c AND h.source='E13'", c=c4)[0]
    check("chaque cote changée est tracée (origine E13)", src > 0, src)
    eid = r.json().get("id")
    r = as_(titular).post(f"/api/v1/pedagogy/e13/{eid}/cancel")
    after = one("SELECT count(*), coalesce(sum(value),0) FROM pedagogy_grades WHERE class_id=:c AND status='NOTE'", c=c4)
    check("annuler l'E13 : les cotes d'avant reviennent exactement (rien n'est supprimé)", r.status_code == 200 and tuple(after) == tuple(before),
          (r.status_code, tuple(before), tuple(after)))


def proclaim_flow(A: dict, prefet, titular, other, h1, lines) -> None:
    """Lot 4g (owner 2026-11-26): the titular clicks « Proclamer »; with pupils still non classés the system asks first; the list
    is archived as read (a later catch-up never changes it); the direction alone cancels, with a reason."""
    from pypdf import PdfReader
    st = as_(titular).get(f"/api/v1/pedagogy/proclamations/state?class_id={h1}")
    p1 = next((c for c in st.json().get("columns", []) if c["code"] == "P1"), None) if st.status_code == 200 else None
    check("l'assistant de la classe : le titulaire peut proclamer, la 1re période est finie et dit quoi faire",
          p1 is not None and st.json()["can_proclaim"] and p1["over"] and st.json()["next"] is not None, (st.status_code, st.text[:300]))
    body = {"class_id": str(h1), "column": "P1"}
    check("un autre enseignant ne proclame pas", as_(other).post("/api/v1/pedagogy/proclamations/proclaim", json=body).status_code == 403)
    r = as_(titular).post("/api/v1/pedagogy/proclamations/proclaim", json=body)
    check("des élèves encore non classés : le système demande d'abord (jamais de blocage)",
          r.status_code == 409 and r.json()["detail"]["code"] == "NON_CLASSES" and r.json()["detail"]["names"], r.text[:200])
    r = as_(titular).post("/api/v1/pedagogy/proclamations/proclaim", json={**body, "accept_non_classes": True})
    check("« Proclamer quand même » : liste gardée, avec qui et combien", r.status_code == 200 and r.json()["classified"] >= 1 and r.json()["non_classified"] >= 1,
          r.text[:200])
    pid = r.json().get("id") if r.status_code == 200 else None
    check("deux fois la même proclamation : refusée", as_(titular).post("/api/v1/pedagogy/proclamations/proclaim", json={**body, "accept_non_classes": True}).status_code == 409)
    before = "\n".join(p.extract_text() for p in PdfReader(io.BytesIO(as_(titular).get(f"/api/v1/pedagogy/proclamations/class.pdf?class_id={h1}&column=P1").content)).pages)
    bahati = next(p for p in as_(prefet).get(f"/api/v1/pedagogy/results/class?class_id={h1}&column=P1").json()["results"] if p["name"].startswith("BAHATI"))
    code, _, mx = lines[0]
    sql("""INSERT INTO pedagogy_grades(school_id,academic_year_id,class_id,student_id,course_code,period_code,status,value,max_value)
        VALUES(:s,:y,:c,:st,:k,'P1','NOTE',:v,:mx) ON CONFLICT (class_id,student_id,course_code,period_code) DO UPDATE SET status='NOTE',value=:v""",
        s=A["id"], y=A["year"], c=h1, st=bahati["student_id"], k=code, v=mx // 2, mx=mx)          # his catch-up mark, after the proclamation
    after = "\n".join(p.extract_text() for p in PdfReader(io.BytesIO(as_(titular).get(f"/api/v1/pedagogy/proclamations/class.pdf?class_id={h1}&column=P1").content)).pages)
    live = next(p for p in as_(prefet).get(f"/api/v1/pedagogy/results/class?class_id={h1}&column=P1").json()["results"] if p["name"].startswith("BAHATI"))
    check("une cote rattrapée après : la liste proclamée ne change pas, le calcul du bulletin oui",
          before == after and "NON CLASSÉS" in after and live["status"] == "CLASSE", (live["status"], before == after))
    arch = as_(titular).get(f"/api/v1/pedagogy/proclamations/archives/{pid}.pdf")
    check("la liste archivée se réimprime à l'identique", arch.status_code == 200 and arch.content[:5] == b"%PDF-", arch.status_code)
    st = as_(prefet).get(f"/api/v1/pedagogy/proclamations/state?class_id={h1}").json()
    check("l'état montre la proclamation (date, auteur)", next(c for c in st["columns"] if c["code"] == "P1")["proclaimed"]["id"] == pid)
    check("le titulaire n'annule pas une proclamation", as_(titular).post(f"/api/v1/pedagogy/proclamations/{pid}/cancel", json={"reason": "Erreur de liste"}).status_code == 403)
    r = as_(prefet).post(f"/api/v1/pedagogy/proclamations/{pid}/cancel", json={"reason": "Liste lue par erreur"})
    check("la direction annule avec un motif ; la classe peut proclamer de nouveau",
          r.status_code == 200 and as_(titular).post("/api/v1/pedagogy/proclamations/proclaim", json={**body, "accept_non_classes": True}).status_code == 200, r.text[:160])
    check("un semestre pas fini ne se proclame pas", as_(titular).post("/api/v1/pedagogy/proclamations/proclaim",
                                                                         json={"class_id": str(h1), "column": "TOT_S1", "accept_non_classes": True}).status_code == 409)
    # the assistant warns by itself (periodic pass): 1re CG B (the pupil who changed class) is over and not proclaimed
    from edusync.adapters.postgres_pedagogy_assistant import assistant
    from three_roles_postgres_integration import ENGINE, text
    ends = one("""SELECT p.ends_on FROM pedagogy_calendar_periods p JOIN pedagogy_calendars c ON c.id=p.calendar_id
        WHERE c.school_id=:s AND c.structure='SEMESTRIEL' AND p.code='P1'""", s=A["id"])[0]
    with ENGINE.begin() as c:
        c.execute(text("SELECT set_config('app.school_id', :s, true), set_config('app.current_school_id', :s, true)"), {"s": str(A["id"])})
        first = assistant(c, A["id"]).run(ends + timedelta(days=10))
        again = assistant(c, A["id"]).run(ends + timedelta(days=10))
    told = one("""SELECT count(*) FROM notifications WHERE user_id=:u AND title LIKE '%pas encore proclamés%'""", u=prefet.user_id)[0]
    check("l'assistant prévient de lui-même : la direction apprend qu'une classe n'est pas proclamée, jamais deux fois",
          first >= 1 and told >= 1 and again == 0, (first, told, again))
    proclaimed_class = one("""SELECT count(*) FROM notifications WHERE user_id=:u AND body LIKE :b""", u=prefet.user_id, b="%1re CG A —%")[0]
    check("une classe déjà proclamée n'est pas signalée", proclaimed_class == 0, proclaimed_class)


def late_pupil(A: dict, prefet, titular, h1, lines) -> None:
    """Lot 4f (owner 2026-11-26): a pupil enrolled after the 1st period, that period then closed. Nobody opens anything: the
    titular gives the marks of the former school in any course, the analysis explains why the pupil is non classé, and the
    marks of the courses the new class also teaches follow the pupil when he changes class."""
    ends = one("""SELECT p.ends_on FROM pedagogy_calendar_periods p JOIN pedagogy_calendars c ON c.id=p.calendar_id
        WHERE c.school_id=:s AND c.structure='SEMESTRIEL' AND p.code='P1'""", s=A["id"])[0]
    kid = pupil(A, h1, "TARDIF", "M")
    sql("UPDATE enrollments SET enrolled_on=:d, enrollment_kind='TRANSFER_IN' WHERE student_id=:s", d=ends + timedelta(days=5), s=kid)
    as_(prefet).post("/api/v1/pedagogy/calendars/SEMESTRIEL/periods/P1/close")
    other_course = next(code for code, _, _ in lines if code != "FRANCAIS")          # a course the titular does not teach
    r = cell(titular, h1, other_course, "P1", kid, "5")
    check("élève arrivé après la 1re période, période clôturée : le titulaire donne sa cote (rattrapage automatique)",
          r.status_code == 200, (r.status_code, r.text[:200]))
    third = next(code for code, _, _ in lines if code not in ("FRANCAIS", other_course))
    r = cell(titular, h1, third, "P1", kid, "4")
    check("et la cote suivante aussi : une cote de rattrapage ne fait pas de lui un élève « présent » à la période", r.status_code == 200, (r.status_code, r.text[:200]))
    stay = next(p for p in as_(prefet).get(f"/api/v1/pedagogy/results/class?class_id={h1}&column=P1").json()["results"] if p["name"].startswith("BAHATI"))
    r = cell(titular, h1, other_course, "P1", stay["student_id"], "5")
    check("mais une cote manquante d'un élève présent depuis le début reste à l'enseignant du cours", r.status_code == 403, r.status_code)
    r = cell(titular, h1, other_course, "P1", kid, "6")
    check("une cote de rattrapage donnée ne change plus (période clôturée)", r.status_code == 409, r.status_code)
    a = as_(titular).get(f"/api/v1/pedagogy/results/missing?class_id={h1}")
    entry = next((p for p in a.json().get("pupils", []) if p["student_id"] == kid), None) if a.status_code == 200 else None
    check("l'analyse explique : arrivé le …, cotes à donner, non classé au 1er semestre, à l'année",
          entry is not None and entry["arrived_on"] and "TOT_S1" in entry["blocks"] and "TG" in entry["blocks"]
          and entry["sentence"].startswith("Arrivé le ") and any(g["can_enter"] for c in entry["courses"] for g in c["gaps"]), (a.status_code, a.text[:300]))
    check("l'analyse n'est pas pour un autre enseignant", as_(with_role("ENSEIGNANT", A)).get(f"/api/v1/pedagogy/results/missing?class_id={h1}").status_code == 403)
    h1b = school_class(A, "SECONDAIRE", "1re CG B", "H1", "CG")
    as_(prefet).post("/api/v1/pedagogy/class-links/accept-suggestions")
    before = one("SELECT count(*) FROM pedagogy_grades WHERE student_id=:s AND class_id=:c", s=kid, c=h1)[0]
    from edusync.adapters.postgres_pedagogy_class_change import PostgresPupilMarks
    from edusync.modules.pedagogy.application.class_change import follow
    from three_roles_postgres_integration import ENGINE, text
    with ENGINE.begin() as c:
        c.execute(text("SELECT set_config('app.school_id', :s, true)"), {"s": str(A["id"])})
        sql_moved = follow(PostgresPupilMarks(c, A["id"], kid), h1, h1b)
        c.execute(text("UPDATE enrollments SET class_id=:n WHERE student_id=:s"), {"n": str(h1b), "s": kid})
    moved = one("SELECT count(*) FROM pedagogy_grades WHERE student_id=:s AND class_id=:c", s=kid, c=h1b)[0]
    src = one("""SELECT h.source FROM pedagogy_grade_history h JOIN pedagogy_grades g ON g.id=h.grade_id WHERE g.student_id=:s
        ORDER BY h.id DESC LIMIT 1""", s=kid)[0]
    check("changement de classe : ses cotes suivent l'élève dans la nouvelle classe, tracées",
          before >= 1 and sql_moved == before and moved == before and src == "CHGT_CLASSE", (before, sql_moved, moved, src))


def school_identity(A: dict) -> None:
    """Lot 4d (owner 2026-11-26): the code, commune and province éducationnelle are entered once for the whole school by its
    system administrator, editable, and every bulletin uses them."""
    admin = with_role("ADMIN_SYSTEME_ECOLE", A)
    def patch(body: dict):
        ov = as_(admin).get("/api/v1/settings/overview").json()["school"]
        return as_(admin).patch("/api/v1/settings/identity", json={"name": ov["name"], **body},
                                headers={"Idempotency-Key": str(uuid.uuid4()), "If-Match": str(ov["version"])})
    r = patch({"mineduc_code": " 7-710 625", "commune": " Kampemba ", "educational_province": "haut-katanga  1"})
    sch = as_(admin).get("/api/v1/settings/overview").json()["school"]
    check("identité du bulletin saisie une fois : code de l'État avec son tiret, province éducationnelle en majuscules",
          r.status_code == 200 and (sch["mineduc_code"], sch["commune"], sch["educational_province"]) == ("7-710625", "Kampemba", "HAUT-KATANGA 1"), (r.status_code, r.text[:200]))
    r = patch({})
    sch = as_(admin).get("/api/v1/settings/overview").json()["school"]
    check("un écran qui ne les envoie pas les garde", r.status_code == 200 and sch["mineduc_code"] == "7-710625" and sch["commune"] == "Kampemba", r.status_code)
    r = patch({"mineduc_code": "7--71"})
    check("deux tirets de suite : refusé", r.status_code == 409, r.status_code)
    r = patch({"mineduc_code": "12/34"})
    check("un code avec d'autres signes que chiffres et lettres : refusé avec un message clair", r.status_code == 409 and "code de l’école" in r.text, r.text[:200])
    r = as_(with_role("ENSEIGNANT", A)).patch("/api/v1/settings/identity", json={"name": "Autre nom", "mineduc_code": "1"},
                                              headers={"Idempotency-Key": str(uuid.uuid4()), "If-Match": "1"})
    check("un enseignant ne modifie pas l'identité de l'école", r.status_code == 403, (r.status_code, r.text[:200]))


def proclamation(prefet, titular, other, h1) -> None:
    """Lot 4e (parent PROCL-TPL-01 / SYN-TPL-01): the class's list of one column and the section's synthesis."""
    r = as_(titular).get(f"/api/v1/pedagogy/proclamations/class.pdf?class_id={h1}&column=P1")
    check("liste de proclamation : un vrai PDF pour le titulaire", r.status_code == 200 and r.content[:5] == b"%PDF-", r.status_code)
    try:
        from pypdf import PdfReader
        txt = "\n".join(p.extract_text() for p in PdfReader(io.BytesIO(r.content)).pages)
        check("liste de proclamation : titre de la période, classement, non classés, élève muté et abandon absents",
              "LISTE DE PROCLAMATION DES RÉSULTATS DE LA 1ère PÉRIODE" in txt and "NON CLASSÉS" in txt and "AMANI" in txt
              and "MUTE" not in txt and "DEPART" not in txt and "Inscrits" in txt, txt[:300])
    except ImportError:
        pass
    check("un autre enseignant n'imprime pas la liste", as_(other).get(f"/api/v1/pedagogy/proclamations/class.pdf?class_id={h1}&column=P1").status_code == 403)
    check("colonne qui n'existe pas au secondaire (P5) : refusée",
          as_(prefet).get(f"/api/v1/pedagogy/proclamations/class.pdf?class_id={h1}&column=P5").status_code == 422)
    r = as_(prefet).get("/api/v1/pedagogy/proclamations/synthesis.pdf?section_code=SECONDAIRE&column=P1")
    check("synthèse de la section : un vrai PDF pour le préfet", r.status_code == 200 and r.content[:5] == b"%PDF-", (r.status_code, r.text[:200]))
    try:
        from pypdf import PdfReader
        txt = "\n".join(p.extract_text() for p in PdfReader(io.BytesIO(r.content)).pages)
        check("synthèse : globale puis par classes, ligne TG, signée par le préfet",
              "SYNTHÈSE DES RÉSULTATS DE LA 1ère PÉRIODE" in txt and "SYNTHÈSE PAR CLASSES" in txt and "1re CG A" in txt and "TG" in txt
              and "Préfet des études" in txt, txt[:300])
    except ImportError:
        pass
    check("le titulaire n'imprime pas la synthèse de la section",
          as_(titular).get("/api/v1/pedagogy/proclamations/synthesis.pdf?section_code=SECONDAIRE&column=P1").status_code == 403)


def official_bulletins(A: dict, prefet, titular, other, h1, names: dict) -> None:
    """Lot 4b: the real MINEDUC page of the class, filled — one page per pupil, the transferred pupil excluded."""
    school_identity(A)
    sql("UPDATE students SET mineduc_id='00011122233344455566677', permanent_number='1234567890123', birth_place='Lubumbashi', birth_date='2009-03-12' WHERE id=:s",
        s=names["AMANI"])
    av = as_(prefet).get(f"/api/v1/pedagogy/bulletins/availability?class_id={h1}").json()
    check("1re Commerciale : le bulletin officiel MINEDUC est disponible, tous les cours sont sur la page officielle",
          av.get("ready") is True and av["ref_class_code"] == "1CG" and av["courses_not_on_official_page"] == [] and av["maxima_changed"] == [], av)
    r = as_(prefet).get(f"/api/v1/pedagogy/bulletins/class.pdf?class_id={h1}")
    check("bulletins de la classe : un vrai PDF", r.status_code == 200 and r.content[:5] == b"%PDF-", r.status_code)
    try:
        from pypdf import PdfReader
        pages = PdfReader(io.BytesIO(r.content)).pages
        texts = [pg.extract_text() for pg in pages]
        check("une page par élève (5), l'élève muté exclu, chaque page avec son seul élève",
              len(pages) == 5 and not any("MUTE" in x for x in texts) and sum("AMANI" in x for x in texts) == 1, len(pages))
        amani = next(x for x in texts if "AMANI" in x)
        check("c'est la vraie page officielle : République, ministère, 1re année Commerciale & Gestion",
              "REPUBLIQUE DEMOCRATIQUE DU CONGO" in amani and "COMMERCIALE" in amani and "Correspondance" in amani, amani[:160])
        check("identité écrite : province éducationnelle, commune, lieu et date de naissance",
              "HAUT-KATANGA 1" in amani and "Kampemba" in amani and {"12", "03", "2009"} <= set(amani.split()), amani[:300])
        bahati = next(x for x in texts if "BAHATI" in x)
        check("un élève non classé : « N.C. » à la place, pas de total", "N.C." in bahati)
    except ImportError:
        pass
    proclamation(prefet, titular, other, h1)
    one_pupil = as_(prefet).get(f"/api/v1/pedagogy/bulletins/class.pdf?class_id={h1}&student_id={names['AMANI']}")
    check("le bulletin d'un seul élève", one_pupil.status_code == 200 and one_pupil.content[:5] == b"%PDF-")
    check("le titulaire imprime les bulletins de sa classe", as_(titular).get(f"/api/v1/pedagogy/bulletins/class.pdf?class_id={h1}").status_code == 200)
    check("un autre enseignant ne les imprime pas", as_(other).get(f"/api/v1/pedagogy/bulletins/class.pdf?class_id={h1}").status_code == 403)


def primary_bulletins(A: dict, prefet, section: str, label: str, level: str, ref: str, last: str, title: str) -> None:
    """Lot 4d: a primary class (trimesters) and a CTEB class (page by domains) — the real page, filled through the server."""
    p1 = school_class(A, section, label, level)
    as_(prefet).post("/api/v1/pedagogy/class-links/accept-suggestions")
    as_(prefet).post("/api/v1/pedagogy/programmes/adopt-official", json={})
    kid = pupil(A, p1, last, "F")
    from three_roles_postgres_integration import ENGINE, text
    with ENGINE.begin() as c:
        lines = c.execute(text("""SELECT l.course_code,l.max_p1 FROM pedagogy_programme_lines l JOIN pedagogy_programmes p ON p.id=l.programme_id
            WHERE p.school_id=:s AND p.ref_class_code=:r AND p.status='VALIDATED' AND l.max_p1>0"""), {"s": str(A["id"]), "r": ref}).all()
    for code, mx in lines:
        sql("""INSERT INTO pedagogy_grades(school_id,academic_year_id,class_id,student_id,course_code,period_code,status,value,max_value)
            VALUES(:s,:y,:c,:st,:k,'P1','NOTE',:v,:mx)""", s=A["id"], y=A["year"], c=p1, st=kid, k=code, v=int(mx) * 3 // 4, mx=mx)
    av = as_(prefet).get(f"/api/v1/pedagogy/bulletins/availability?class_id={p1}").json()
    check(f"{ref} : la page officielle est disponible, telle quelle", av.get("ready") is True and av.get("rebuilt") is False and av.get("ref_class_code") == ref, av)
    r = as_(prefet).get(f"/api/v1/pedagogy/bulletins/class.pdf?class_id={p1}")
    try:
        from pypdf import PdfReader
        txt = PdfReader(io.BytesIO(r.content)).pages[0].extract_text().replace("’", "'") if r.status_code == 200 else ""
        res = as_(prefet).get(f"/api/v1/pedagogy/results/class?class_id={p1}&column=P1").json()["results"][0]
        check(f"{ref} : bulletin rempli (élève, 1re période, total et pourcentage du résultat)",
              title in txt and last in txt and str(res["total"]) in txt.split() and res["percent"] in txt, (r.status_code, res.get("total")))
    except ImportError:
        pass


def referential_fixes() -> None:
    """Lot 4b: programmes adopted BEFORE the correction of the referential (official bulletins) are corrected once."""
    from three_roles_postgres_integration import ENGINE, text
    print("\n== V2 lot 4b — programmes déjà adoptés corrigés d'après les bulletins officiels (23/11/2026)")
    B = school("C")
    grant_pedagogy(B["id"])
    prefet = with_role("PREFET_ETUDES", B)
    c4 = school_class(B, "SECONDAIRE", "4e Foresterie", "H4", "FOR")
    c1 = school_class(B, "SECONDAIRE", "1re Hydro", "H1", "HYDRO")
    c5 = school_class(B, "SECONDAIRE", "4e Vétérinaire", "H4", "VET")
    as_(prefet).post("/api/v1/pedagogy/class-links/accept-suggestions")
    links = dict(one_all("SELECT k.ref_class_code, k.class_id FROM pedagogy_class_links k WHERE k.class_id = ANY(:ids)", ids=[str(c4), str(c1), str(c5)]))
    check("les classes sont reliées à 4FOR, 1HYDRO et 4VET", {"4FOR", "1HYDRO", "4VET"} <= set(links), links)
    as_(prefet).post("/api/v1/pedagogy/programmes/adopt-official", json={})
    prog = dict(one_all("SELECT ref_class_code, id FROM pedagogy_programmes WHERE school_id=:s", s=B["id"]))
    check("le référentiel corrigé n'a plus « Pour le contrôle » : programme 4FOR adopté sans ce faux cours",
          one("SELECT count(*) FROM pedagogy_programme_lines WHERE programme_id=:p AND course_code='POUR_LE_CONTROLE'", p=prog["4FOR"])[0] == 0)
    check("1HYDRO adoptée avec les « Travaux pratiques » de la page officielle",
          one("SELECT count(*) FROM pedagogy_programme_lines WHERE programme_id=:p AND course_code='TRAVAUX_PRATIQUES'", p=prog["1HYDRO"])[0] == 1)
    # the state of a school that adopted BEFORE the correction: the fake course is there, the official one missing
    sql("INSERT INTO ref_courses(code,label) VALUES('POUR_LE_CONTROLE','Pour le contrôle') ON CONFLICT DO NOTHING")
    for cls in ("4FOR", "4VET"):
        sql("UPDATE pedagogy_programme_lines SET sort_order=sort_order+1 WHERE programme_id=:p AND sort_order>=3", p=prog[cls])
        sql("""INSERT INTO pedagogy_programme_lines(programme_id,school_id,course_code,sort_order,source,mandatory,has_exam,calculable,semester_structure,
              max_p1,max_p2,max_ex1,max_p3,max_p4,max_ex2,max_p5,max_p6,max_ex3) VALUES(:p,:s,'POUR_LE_CONTROLE',3,'OFFICIEL',true,true,true,true,10,10,20,10,10,20,0,0,0)""",
            p=prog[cls], s=B["id"])
    sql("DELETE FROM pedagogy_programme_lines WHERE programme_id=:p AND course_code='TRAVAUX_PRATIQUES'", p=prog["1HYDRO"])
    kid = pupil(B, c5, "VETO", "F")
    sql("""INSERT INTO pedagogy_grades(school_id,academic_year_id,class_id,student_id,course_code,period_code,status,value,max_value,entered_by)
        VALUES(:s,:y,:c,:st,'POUR_LE_CONTROLE','P1','NOTE',7,10,:m)""", s=B["id"], y=B["year"], c=c5, st=kid, m=prefet.membership_id)
    migration = (Path(__file__).resolve().parents[2] / "backend/migrations/0128_pedagogy_referential_fixes.sql").read_text(encoding="utf-8")
    for _ in range(2):                                                          # the update runs again: nothing changes twice
        with ENGINE.begin() as c:
            c.exec_driver_sql(migration, execution_options={"no_parameters": True})
    order4 = [r[0] for r in one_all("SELECT course_code FROM pedagogy_programme_lines WHERE programme_id=:p ORDER BY sort_order", p=prog["4FOR"])]
    check("4FOR adoptée avant la correction : « Pour le contrôle » retiré, ordre officiel recompacté (1, 2, 3…)",
          "POUR_LE_CONTROLE" not in order4 and [r[0] for r in one_all("SELECT sort_order FROM pedagogy_programme_lines WHERE programme_id=:p ORDER BY sort_order",
          p=prog["4FOR"])] == list(range(1, len(order4) + 1)) and order4[:3] == ["RELIGION", "EDUCATION_A_LA_VIE", "EDUCATION_CIVIQUE_ET_MORALE"], order4[:4])
    check("une cote déjà saisie n'est jamais effacée : 4VET garde la ligne et sa cote, la trace le dit",
          one("SELECT count(*) FROM pedagogy_programme_lines WHERE programme_id=:p AND course_code='POUR_LE_CONTROLE'", p=prog["4VET"])[0] == 1
          and one("SELECT count(*) FROM pedagogy_grades WHERE student_id=:s", s=kid)[0] == 1
          and one("SELECT outcome FROM pedagogy_referential_fixes WHERE programme_id=:p AND fix_code='4B-DEL-POUR_LE_CONTROLE'", p=prog["4VET"])[0] == "KEPT_GRADES")
    tp = one_all("SELECT sort_order, has_exam, max_p1, max_ex1 FROM pedagogy_programme_lines WHERE programme_id=:p AND course_code='TRAVAUX_PRATIQUES'", p=prog["1HYDRO"])
    last = one("SELECT max(sort_order) FROM pedagogy_programme_lines WHERE programme_id=:p", p=prog["1HYDRO"])[0]
    check("1HYDRO : les « Travaux pratiques » manquants ajoutés une seule fois, à la fin, sans examen, 100 par période",
          len(tp) == 1 and tp[0][0] == last and tp[0][1] is False and tp[0][2] == 100 and tp[0][3] == 0, tp)
    check("chaque correction appliquée est tracée pour l’école (une fois par programme)",
          one("SELECT count(*) FROM pedagogy_referential_fixes WHERE school_id=:s", s=B["id"])[0] >= 3)


def one_all(query: str, **params):
    from three_roles_postgres_integration import ENGINE, text
    with ENGINE.begin() as c:
        return c.execute(text(query), {k: (str(v) if isinstance(v, uuid.UUID) else v) for k, v in params.items()}).all()


def sql_all(A: dict, class_id) -> list[tuple[str, str, int]]:
    """Calculable courses of the class with a P1 maximum: (code, label, max P1)."""
    from three_roles_postgres_integration import ENGINE, text
    with ENGINE.begin() as c:
        rows = c.execute(text("""SELECT l.course_code,k.label,l.max_p1 FROM pedagogy_programme_lines l JOIN ref_courses k ON k.code=l.course_code
            JOIN pedagogy_programmes p ON p.id=l.programme_id JOIN pedagogy_class_links lk ON lk.ref_class_code=p.ref_class_code AND lk.school_id=p.school_id
            WHERE lk.class_id=:c AND p.status='VALIDATED' AND l.calculable AND l.max_p1>0 ORDER BY l.sort_order"""), {"c": str(class_id)}).all()
    return [(r[0], r[1], int(r[2])) for r in rows]


def main() -> int:
    run()
    referential_fixes()
    CLIENT.__exit__(None, None, None)
    fails = [r for r in RESULTS if r[0] == "FAIL"]
    print(f"\n{len(RESULTS) - len(fails)}/{len(RESULTS)} PASS · {len(fails)} FAIL")
    return 1 if fails else 0


if __name__ == "__main__":
    raise SystemExit(main())
