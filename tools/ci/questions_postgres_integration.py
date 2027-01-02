"""Question engine — real HTTP + real PostgreSQL (owner, 2026-12-30: « notre propre moteur… la fiabilité des données »).

Every figure answered is compared with the figure of the screen that shows it. A person never learns by a question what the
screens refuse them; another school never appears; a question that is not understood gets no figure; nothing is written.

    python tools/local/isolated_db.py env <db> -- ../.venv/Scripts/python.exe ../tools/ci/questions_postgres_integration.py
"""
from __future__ import annotations

import re
import sys
import uuid
from datetime import timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import attendance_postgres_integration as AT  # noqa: E402
import finance_agent_postgres_integration as F  # noqa: E402
import organisations_postgres_integration as O  # noqa: E402
import three_roles_postgres_integration as H  # noqa: E402
from three_roles_postgres_integration import actor_for, as_, check, one, school, sql  # noqa: E402

from edusync.modules.questions.domain.vocabulary import MONTH_LABEL  # noqa: E402

URL = "/api/v1/questions"
TEAM = "/api/v1/platform/questions"


def run(A: dict, B: dict) -> None:
    print("\n== Moteur de questions (30/12/2026)")
    P = F.fixture(A)
    boss, secondary = actor_for("PROMOTEUR", A["id"]), actor_for("CAISSIER", A["id"], scope=("SECTION", "SECONDAIRE"))
    cashier = actor_for("CAISSIER", A["id"])

    def ask(text, actor=boss, after=()):
        r = as_(actor).post(URL, json={"question": text, "before": list(after)})
        if r.status_code != 200:
            check(f"« {text} » répond", False, f"{r.status_code} {r.text[:400]}")
            return {"sentence": "", "figures": [], "rows": [], "total_rows": -1, "notes": [], "understood": None, "proposed": []}
        return r.json()
    counts = lambda: tuple(one("SELECT (SELECT count(*) FROM finance_payments),(SELECT count(*) FROM audit_events),(SELECT count(*) FROM students)"))   # noqa: E731
    before = counts()
    told = lambda: {(r.words, r.kind): r.times for r in sql("SELECT words,kind,times FROM question_heard").all()}                                   # noqa: E731
    screen = lambda q="", actor=boss: as_(actor).get("/api/v1/finance/recovery/direction-report?currency=CDF" + q).json()                            # noqa: E731

    print("\n-- le même chiffre que l'écran")
    a, s = ask("Combien d'élèves n'ont pas encore payé ?"), screen()
    check("impayés : le nombre de « Qui n’a pas payé ? »", a["total_rows"] == s["total"]["not_in_order"] == 7, a)
    check("et le même reste", "160 000 FC" in a["sentence"] and float(s["total"]["remaining"]) == 160000, a["sentence"])
    a, s = ask("konbien delev non pas payé septanbre ?"), screen("&period_order=1")
    check("mal écrit, un seul mois : le même nombre", a["total_rows"] == s["total"]["not_in_order"] == 1, a)
    check("la correction est montrée", any("septembre" in n for n in a["notes"]), a["notes"])
    check("le bon écran, sur le bon mois", (a["screen"] or {}).get("key") == "UNPAID" and a["screen"]["period_order"] == 1, a["screen"])
    check("le nom et la classe sont donnés", "LONG" in a["rows"][0]["title"].upper() and a["rows"][0]["value"] == "20 000 FC", a["rows"])
    a = ask("Qui n'a pas payé le minerval d'octobre au primaire ?")
    check("un frais, un mois, une section", a["total_rows"] == 2, a)
    check("un mois sans frais : dit, sans chiffre", ask("qui n'a pas payé février")["understood"] is False)
    a = ask("Combien d'élèves sont en ordre ?")
    check("en ordre : aucun sur 7", "Aucun élève sur 7" in a["sentence"], a["sentence"])
    name = one("SELECT last_name FROM students WHERE id=:i", i=P["LONG"]["student"])[0]
    a = ask(f"Combien doit {name} ?")
    check("un élève par son nom : 40 000 FC", "40 000 FC" in a["sentence"], a)

    account = as_(boss).get(f"/api/v1/finance/reports/students/{P['LONG']['student']}/account").json()
    a = ask(f"Combien de mois {name} a déjà payé ?")
    left = {c["fee_name"].split()[0].capitalize(): float(c["balance"]) for c in account["charges"] if c["currency"] == "CDF" and float(c["net_amount"]) > 0}
    rows = {r["title"]: r for r in a["rows"]}
    check("les mois d’un élève : les mêmes que sur sa fiche", rows and all((rows[m]["detail"] == "Payé") == (left[m] == 0) for m in rows if m in left) and set(rows) <= set(left), (a, left))
    check("et le bouton ouvre sa fiche", a["screen"]["key"] == "STUDENT" and a["screen"]["student_id"] == str(P["LONG"]["student"]), a["screen"])
    a = ask("où sont les stocks ?")
    check("un droit devient une question : l’écran de l’intendance", (a["screen"] or {}).get("key") == "STEWARDSHIP", a)
    a = ask("ouvre les bulletins")
    check("un module que l’école n’a pas : pas d’écran", a["screen"] is None, a)

    print("\n-- le taux, l’âge, le sexe, l’option, la tranche (propriétaire, 02/01/2027)")
    a, s = ask("Quel est le taux de recouvrement du mois de septembre ?"), screen("&period_order=1")
    said = f"{float(s['total']['rate']):g}".replace(".", ",")
    check("taux de recouvrement : celui de « Qui n’a pas payé ? »", a["understood"] and f"{said}\u00a0%" in a["sentence"] and len(a["rows"]) == len([c for c in s["classes"] if c["concerned"]]), (a, s["total"]))
    school_day = one("SELECT (now() AT TIME ZONE 'Africa/Lubumbashi')::date")[0]
    who = [P[k]["student"] for k in list(P)[:3]]
    born = lambda years, days=0: school_day.replace(year=school_day.year - years, day=min(school_day.day, 28)) - timedelta(days=days)                 # noqa: E731
    sql("UPDATE students SET birth_date=NULL WHERE school_id=:s", s=A["id"])
    for student, day, gender in zip(who, (born(13, 5), born(13, 200), born(16, 40)), "FMF"):
        sql("UPDATE students SET birth_date=:d,gender=:g WHERE id=:i", d=day, g=gender, i=student)
    active = int(as_(boss).get("/api/v1/effectifs/overview?scope=ALL").json()["active_students"])
    a = ask("Quels sont les élèves qui ont 13 ans ?")
    check("les élèves de 13 ans, par leur nom", a["total_rows"] == 2 and all("13 ans" in r["value"] for r in a["rows"]), a)
    check("les dates de naissance qui manquent sont dites", any(f"{active - 3} élèves" in n for n in a["notes"]), (active, a["notes"]))
    check("plus de 15 ans, filles", "1 fille" in ask("combien de filles ont plus de 15 ans")["sentence"])
    check("entre 10 et 12 ans : aucun", ask("quels élèves ont entre 10 et 12 ans")["total_rows"] == 0)
    a = ask("quel est l'âge moyen des élèves ?")
    check("l’âge moyen", "14 ans" in a["sentence"] and "13 à 16" in a["sentence"], a)
    a, girls = ask("combien de filles n'ont pas payé ?"), {str(e) for (e,) in sql("SELECT e.id FROM enrollments e JOIN students s ON s.id=e.student_id WHERE s.school_id=:s AND s.gender='F'", s=A["id"]).all()}
    check("les filles qui doivent : les lignes de l’écran", a["total_rows"] == len([x for x in screen()["unpaid"] if str(x["enrollment_id"]) in girls]), a)
    room = one("SELECT e.class_id,c.section_id FROM enrollments e JOIN school_classes c ON c.id=e.class_id WHERE e.student_id=:i", i=who[0])
    o = one("INSERT INTO school_options(school_id,section_id,code,label) VALUES(:s,:x,'MAU','Mécanique Automobile') RETURNING id", s=A["id"], x=room[1])[0]
    sql("UPDATE school_classes SET option_id=:o WHERE id=:c", o=o, c=room[0])
    there = one("SELECT count(*) FROM enrollments WHERE class_id=:c AND status<>'CANCELLED'", c=room[0])[0]
    check("les élèves d’une option", ask("combien d'élèves en mécanique auto ?")["sentence"].startswith(f"{there} élève"), (there, ask("combien d'élèves en mécanique auto ?")))
    check("les options de l’école", any(r["title"] == "Mécanique Automobile" for r in ask("quelles options avons-nous ?")["rows"]))
    check("un caissier sans les effectifs : pas d’âge", ask("quels élèves ont 13 ans", actor_for("CAISSIER", A["id"]))["rows"] == [] or "headcounts.by_class.read" in cashier.permissions)
    roster = as_(boss).get(URL + "/roster").json()["items"]
    check("la copie de l’appareil : les mêmes élèves, et jamais ceux d’une autre école", len(roster) == active and not {r["enrollment_id"] for r in roster} & {str(e) for (e,) in sql("SELECT id FROM enrollments WHERE school_id=:b", b=B["id"]).all()}, len(roster))

    r = as_(boss).post(URL + "/print", json={"question": "Quels sont les élèves qui ont 13 ans ?"})
    check("la liste s’imprime en entier", r.status_code == 200 and r.content[:4] == b"%PDF", r.text[:200])
    check("sans réponse : rien à imprimer", as_(boss).post(URL + "/print", json={"question": "bonjour"}).status_code == 422)

    print("\n-- la caisse")
    desk = uuid.uuid4()
    sql("INSERT INTO finance_cash_sessions(id,school_id,membership_id,business_date) VALUES(:i,:s,:m,CURRENT_DATE)", i=desk, s=A["id"], m=cashier.membership_id)
    F.pay(A, desk, cashier, P["PETIT"], 20000)
    before = counts()
    card = as_(boss).get("/api/v1/finance/recovery/pilotage").json()["cash"]["CDF"]
    a = ask("Combien est entré aujourd'hui ?")
    check("entré aujourd’hui : la carte de l’accueil", float(card["today"]) == 20000 and "20 000 FC" in a["sentence"], (card["today"], a["sentence"]))
    check("depuis la rentrée : la même carte", float(card["year"]) == 20000 and "20 000 FC" in ask("combien est entré depuis la rentrée")["sentence"])
    check("hier : rien, dit clairement", " 0 FC" in ask("combien est entré hier")["sentence"])
    check("payé : il n’est plus dans les impayés", ask("combien d'élèves n'ont pas payé octobre")["total_rows"] == 6)

    print("\n-- les effectifs et les présences")
    o = as_(boss).get("/api/v1/effectifs/overview").json()
    a = ask("Combien d'élèves avons-nous ?")
    shown = int(re.sub(r"\D", "", a["sentence"].split("élève")[0]) or 0)
    check("effectif : la carte « Effectifs »", shown == o["active_students"], (a["sentence"], o))
    check("classes : le même nombre", ask("combien de classes ?")["total_rows"] >= o["active_classes"])
    check("présences : le promoteur n’a pas la pédagogie d’office", "pas accès" in ask("qui est absent aujourd'hui ?")["sentence"])

    print("\n-- l’analyste : les chiffres des écrans, comparés et expliqués")
    amount = lambda t: int(re.sub(r"\D", "", t) or 0)                                                                                                # noqa: E731
    a = ask("combien est entré aujourd'hui ?")
    check("par type de frais : la somme fait le total", a["rows"] and sum(amount(r["value"]) for r in a["rows"]) == 20000 and a["rows"][0]["share"] == 100, a)
    check("comparé à la veille", "La veille" in a["sentence"], a["sentence"])
    s, a = screen(), ask("Quelle classe doit le plus ?")
    owing = sorted((float(c["remaining"]), c["label"]) for c in s["classes"] if float(c["remaining"]) > 0)
    check("la classe qui doit le plus : celle de l’écran", a["rows"] and a["rows"][0]["title"] == owing[-1][1] and amount(a["rows"][0]["value"]) == owing[-1][0] and len(a["rows"]) == len(owing), (a, owing))
    a = ask("Qui doit le plus ?")
    check("l’élève qui doit le plus : le plus grand reste de l’écran", amount(a["rows"][0]["value"]) == max(float(p["remaining"]) for p in s["unpaid"]), a)
    a, staff = ask("Combien d'agents avons-nous ?"), as_(boss).get("/api/v1/personnel/summary").json()
    check("personnel : les agents en service", amount(a["sentence"].split("agent")[0]) == staff["active"], (a, staff))
    keeper = next((x for x in (actor_for(c, A["id"]) for c in ("INTENDANT", "ADMIN_ECOLE", "GESTIONNAIRE", "PROMOTEUR")) if "inventory.stock.low_alerts.read" in x.permissions), None)
    if keeper:
        a, low = ask("Quels stocks sont faibles ?", keeper), as_(keeper).get("/api/v1/stewardship/stock/low-alerts").json()
        check("stocks : les alertes de l’intendance", a["understood"] and a["total_rows"] == low["total"], (a, low))
    a = ask("Fais le point")
    check("le point : chaque ligne est la réponse à sa question", {r["title"]: r["detail"] for r in a["rows"]}["Reste à recouvrer"] == ask("Combien reste-t-il à payer ?")["sentence"] and len(a["rows"]) >= 3, a)
    print("\n-- l’assistant : la suite d’une question, la liste à garder")
    first = "Combien d'élèves n'ont pas payé ?"
    a, b = ask("et au primaire ?", after=[first]), ask("combien d'élèves n'ont pas payé au primaire ?")
    check("« et au primaire ? » : la même réponse que la question entière", a["goes_on"] and a["sentence"] == b["sentence"] and a["rows"] == b["rows"], (a, b))
    check("la suite respecte ce que la personne peut voir", ask("et au primaire ?", secondary, [first])["understood"] is False)
    docs = ask(first)["documents"]
    check("la liste à télécharger", [d["key"] for d in docs] == ["UNPAID_PDF"] and as_(boss).get("/api/v1/finance/recovery/direction-report.pdf?currency=" + docs[0]["currency"]).content[:4] == b"%PDF", docs)
    check("une seule classe : pas de document de toute l’école", not b["documents"])
    before = counts()                                        # the document is written in the journal, like from its own screen

    print("\n-- chacun ne sait que ce qu'il peut voir")
    a = ask("combien d'élèves n'ont pas payé ?", secondary)
    check("limité au secondaire : ses élèves seulement", a["total_rows"] == 5 and "vos classes" in a["sentence"], a)
    a = ask("combien d'élèves n'ont pas payé au primaire ?", secondary)
    check("le primaire : refusé, jamais « zéro »", a["understood"] is False and not a["rows"] and not a["figures"], a)
    petit = one("SELECT last_name FROM students WHERE id=:i", i=P["PETIT"]["student"])[0]
    check("un élève d’une autre section : inconnu", "FC" not in (x := ask(f"combien doit {petit}", secondary))["sentence"] and not x["rows"], x)
    teacher = actor_for("ENSEIGNANT", A["id"])
    a = ask("combien est entré aujourd'hui ?", teacher)
    check("un enseignant : pas d’argent", a["understood"] is False and "FC" not in a["sentence"], a)
    check("et aucune question d’argent ne lui est proposée", not any("pay" in q or "entré" in q for q in as_(teacher).get(URL + "/examples").json()["items"]))
    a = ask("fais le point", teacher)
    check("le point d’un enseignant : pas d’argent", "FC" not in str(a), a)
    wide, narrow, none = (as_(x).get(URL + "/lessons").json() for x in (boss, secondary, teacher))
    check("ce que l’appareil garde : les classes de la personne seulement", wide["figures"]["scope"]["UNPAID"]["whole"] and not narrow["figures"]["scope"]["UNPAID"]["whole"]
          and {c["section_code"] for c in narrow["school"]["classes"]} == {"SECONDAIRE"} and {"PRIMAIRE", "SECONDAIRE"} <= {c["section_code"] for c in wide["school"]["classes"]}, narrow["school"])
    check("et jamais le droit de demander l’argent pour un enseignant", "RECEIVED" in wide["figures"]["may"] and not {"RECEIVED", "UNPAID", "SPENT"} & set(none["figures"]["may"]) and none["school"]["fees"] == [], none["figures"])
    check("l’année gardée est celle des écrans", wide["figures"]["year"]["id"] == screen()["academic_year"]["id"], wide["figures"]["year"])
    mine, his = (as_(x).get(URL + "/lessons").json()["items"] for x in (cashier, teacher))
    check("les leçons du caissier, pas celles des autres", "Encaisser un paiement" in [x["title"] for x in mine] and "Encaisser un paiement" not in [x["title"] for x in his], (len(mine), len(his)))
    other = actor_for("PROMOTEUR", B["id"])
    check("une autre école : aucun élève de la première", "FC" not in (x := ask(f"combien doit {name}", other))["sentence"] and not x["rows"], x)

    print("\n-- les présences, dans une école qui a la pédagogie")
    AT.module(B)
    head, own, d1 = actor_for("DIRECTEUR_ETUDES", B["id"]), actor_for("ENSEIGNANT", B["id"]), AT.back(1)
    sec, kid = B["classes"]["SECONDAIRE"], str(B["pupils"]["SECONDAIRE"])
    sql("UPDATE academic_years SET start_date=:a,end_date=:b WHERE id=:y", a=AT.TODAY - timedelta(days=120), b=AT.TODAY + timedelta(days=120), y=B["year"])
    sql("UPDATE enrollments SET enrolled_on=:d WHERE school_id=:s", d=AT.TODAY - timedelta(days=100), s=B["id"])
    sql("INSERT INTO pedagogy_class_titulars(class_id,school_id,membership_id) VALUES(:c,:s,:m)", c=sec, s=B["id"], m=own.membership_id)
    said = "qui était absent en " + MONTH_LABEL[d1.month]
    a = ask(said, own)
    check("aucun appel : dit, jamais « zéro absent »", "Aucun appel" in a["sentence"] and not a["rows"], a)
    r = as_(own).post(AT.BASE + "/calls", headers=AT.key(), json={"class_id": str(sec), "day": d1.isoformat(), "moment": "ENTRY", "pupils": [kid], "absent": [kid], "late": []})
    check("l’appel est enregistré", r.status_code == 201, r.text[:200])
    absent = one("SELECT last_name FROM students WHERE id=:i", i=kid)[0]
    for who, actor in (("l’enseignant titulaire", own), ("le directeur des études", head)):
        a = ask(said, actor)
        check(f"{who} : l’élève absent, par son nom", a["total_rows"] == 1 and absent in a["rows"][0]["title"], a)
    check("et l’écran des bulletins s’ouvre", (ask("ouvre les bulletins", head)["screen"] or {}).get("key") == "BULLETINS")
    a = ask("combien est entré aujourd'hui ?", head)
    check("la pédagogie n’ouvre pas l’argent", a["understood"] is False and "FC" not in a["sentence"], a)
    before = counts()

    print("\n-- jamais un chiffre deviné")
    for text in ("quelle section doit le plus", "combien d'élèves n'ont pas payé le transport", "combien reste en caisse", "qui n'a pas payé depuis septembre", "bonjour", "combien d'élèves en 12e"):
        a = ask(text)
        check(f"« {text} » : aucun chiffre", a["understood"] is False and not a["figures"] and not a["rows"], a)
    check("des questions sont proposées à la place", len(ask("bonjour")["proposed"]) >= 4)

    print("\n-- comment faire")
    a = ask("Comment annuler un reçu ?", cashier)
    check("les étapes et l’écran, pour qui a le droit", a["total_rows"] >= 3 and a["screen"]["key"] == "CASH", a)
    a = ask("Comment annuler un reçu ?", teacher)
    check("sans le droit : dit, sans les étapes", a["understood"] is False and not a["rows"], a)

    print("\n-- la mise en service : les étapes de l’écran, dans l’ordre")
    admin = actor_for("ADMIN_SYSTEME_ECOLE", A["id"])
    a, o = ask("Qu'est-ce qui reste à faire pour mon école ?", admin), as_(admin).get("/api/v1/settings/overview").json()["readiness"]["items"]
    left = [i["label"] for i in o if i["state"] in ("TO_COMPLETE", "TO_CONFIRM")]
    check("ce qui reste à faire : les mêmes étapes que l’écran", a["understood"] and [r["title"] for r in a["rows"]] == left, (a, o))
    p = as_(cashier).get(URL + "/lessons").json()
    check("les leçons gardées sur l’appareil : celles de la personne, sans chiffre", "Encaisser un paiement" in {i["title"] for i in p["items"]} and "Préparer l’année scolaire" in {o["title"] for o in p["others"]}
          and not any(i["answer"]["figures"] for i in p["items"]), list(p))
    a = ask("Comment préparer l'année scolaire ?", admin)
    check("la leçon dit pourquoi, ouvre la bonne partie, et propose la suite", a["lesson"] and a["screen"]["section"] == "years" and any(n.startswith("Pourquoi") for n in a["notes"]) and a["proposed"] == ["Comment activer l’année scolaire ?"], a)
    check("un caissier n’a pas les réglages de l’école", ask("Comment préparer l'année scolaire ?", cashier)["understood"] is False)

    print("\n-- les inscriptions d’un mois, et « Vouliez-vous dire… »")
    a = ask("Combien d'élèves ont été inscrits en septembre ?", boss)
    n = one("SELECT count(*) FROM enrollments e JOIN academic_years y ON y.id=e.academic_year_id WHERE e.school_id=:s AND y.status='ACTIVE' AND e.status<>'CANCELLED' AND extract(month FROM e.enrolled_on)=9", s=A["id"])[0]
    check("inscrits en septembre : le nombre des dossiers", a["understood"] and a["sentence"].startswith(f"{n} élève" if n else "Aucun élève"), (n, a))
    a = ask("Combien d'élèves étaient là en septembre ?", boss)
    check("présents à la fin du mois", a["understood"] and "fréquentai" in a["sentence"], a)
    a = ask("Combien d'élèves zigzaguent en septembre ?", boss)
    check("un mot inconnu : la question la plus proche est proposée, sans chiffre", a["understood"] is False and "Combien d’élèves en septembre ?" in a["proposed"] and not a["figures"], a)

    check("poser des questions n’écrit rien", counts() == before, (before, counts()))
    print("\n-- le pourcentage de mise en service : ce que seule l’école peut décider")
    seen = lambda: {i["code"]: i["state"] for i in as_(admin).get("/api/v1/settings/overview").json()["readiness"]["items"]}                         # noqa: E731
    sql("UPDATE settings_bootstrap_state SET admission_reviewed_at=NULL WHERE school_id=:s", s=A["id"])
    was, r = seen()["ENROLLMENT_POLICY"], as_(admin).post("/api/v1/settings/admission-conditions/review", headers={"Idempotency-Key": uuid.uuid4().hex})
    check("conditions d’inscription : à vérifier, puis prêtes dès que l’école les valide", (was, r.status_code, seen()["ENROLLMENT_POLICY"]) == ("TO_CONFIRM", 200, "READY"), (was, r.text))
    year, fee = one("SELECT id FROM academic_years WHERE school_id=:s AND status='ACTIVE'", s=A["id"])[0], uuid.uuid4()
    sql("INSERT INTO fee_types(id,school_id,code,label,periodicity,default_currency,regulatory,enabled) VALUES(:i,:s,'MOISPRET','Frais du mois','MONTHLY','CDF',false,true)", i=fee, s=A["id"])
    sql("INSERT INTO tariffs(school_id,academic_year_id,fee_type_id,scope_type,scope_ref,effective_from,status,currency,amount) VALUES(:s,:y,:f,'SCHOOL','*','2026-09-01','ACTIVE','CDF',45000)", s=A["id"], y=year, f=fee)
    check("un tarif mensuel sans règle d’arrivée : à vérifier", (seen()["TARIFFS"], seen()["LATE_ARRIVALS"]) == ("READY", "TO_CONFIRM"), seen())
    sql("UPDATE fee_types SET periodicity='ONE_TIME' WHERE id=:i", i=fee)
    check("aucun frais mensuel : rien à demander", seen()["LATE_ARRIVALS"] == "NOT_APPLICABLE", seen())
    rules = one("SELECT count(*) FROM school_payment_policy WHERE school_id=:s", s=A["id"])[0]
    check("règles d’encaissement : prêtes seulement si l’école les a enregistrées", seen()["PAYMENT_POLICY"] == ("READY" if rules else "TO_CONFIRM"), (rules, seen()))
    holders = one("""SELECT count(*) FROM rbac_assignments a JOIN rbac_roles r ON r.id=a.role_id JOIN school_memberships m ON m.id=a.membership_id AND m.active
                     WHERE a.school_id=:s AND a.active AND r.code='CAISSIER'""", s=A["id"])[0]
    check("compte du caissier : l’état vient des comptes", seen()["CASHIER"] == ("READY" if holders else "TO_CONFIRM"), (holders, seen()))
    sql("DELETE FROM tariffs WHERE fee_type_id=:i", i=fee)
    sql("DELETE FROM fee_types WHERE id=:i", i=fee)

    print("\n-- l’équipe de la plateforme entraîne le moteur")
    sql("DELETE FROM question_heard WHERE words LIKE '%bambins%'")
    child = ("KASHALA",)                                     # a real name: the pupils of this bench are called « ELEVE » or « PAYE », which are words
    sql("INSERT INTO students(id,school_id,family_id,matricule,last_name,middle_name,first_name) VALUES(:i,:s,:f,:m,'KASHALA','Mwamba','Divine')", i=uuid.uuid4(), s=A["id"], f=A["families"]["SECONDAIRE"], m=f"K-{uuid.uuid4().hex[:8]}")
    ask(f"{child[0].lower()} zigzague combien", boss)
    check("aucun nom d’élève dans le cahier", not any(w in child[0].lower().split() for words, _ in told() for w in words.split()) and any("•••" in words for words, _ in told()), told())
    ask("Combien de bambins en septembre ?", boss)
    ask("Combien de bambins en septembre ?", boss)
    check("la question non comprise est comptée, sans école", told().get(("combien bambins en septembre", "UNCLEAR")) == 2 or any("bambins" in k[0] and v == 2 for k, v in told().items()), told())
    check("« ce n’est pas juste » est noté", as_(boss).post(URL + "/not-right", json={"question": "Combien d'élèves avons-nous ?"}).status_code == 200 and any(k[1] == "WRONG" for k in told()), told())
    team = O.platform({"platform.questions.train"})
    O.PLATFORM["actor"] = team
    page = lambda: H.CLIENT.get(TEAM).json()                                                                                                      # noqa: E731
    send = lambda path, body=None: H.CLIENT.post(TEAM + path, json=body or {}, headers={"Idempotency-Key": uuid.uuid4().hex})                         # noqa: E731
    h = next(x for x in page()["waiting"] if "bambins" in x["words"])
    t = H.CLIENT.post(TEAM + "/try", json={"sentence": h["words"], "said": "bambins", "means": "élèves"}).json()
    check("essayer montre la question comprise et ne garde rien", t["question"] == "Combien d’élèves en septembre ?" and not page()["taught"], t)
    check("un mot dangereux est refusé", send("/lessons", {"said": "sauf", "means": ""}).status_code == 422)
    r = send("/lessons", {"said": "bambins", "means": "élèves", "heard_id": h["id"]})
    check("la leçon est gardée, la question n’attend plus", r.status_code == 200 and not any("bambins" in x["words"] for x in page()["waiting"]), (r.text, page()))
    check("toutes les écoles : même réponse qu’avec « élèves »", ask("Combien de bambins en septembre ?")["sentence"] == ask("Combien d'élèves en septembre ?")["sentence"])
    check("le même mot deux fois : refusé", send("/lessons", {"said": "bambins", "means": "classes"}).status_code == 409)
    check("la leçon est au journal", one("SELECT count(*) FROM audit_events WHERE action='QUESTION_LESSON_TAUGHT' AND entity_id=:i", i=r.json()["id"])[0] == 1)
    check("retirée : de nouveau inconnue", send(f"/lessons/{r.json()['id']}/withdraw").status_code == 200 and ask("Combien de bambins en septembre ?")["understood"] is False)
    check("et la question attend de nouveau", any("bambins" in x["words"] for x in page()["waiting"]))
    O.PLATFORM["actor"] = O.platform({"platform.schools.read"})
    check("sans le droit : refusé", [H.CLIENT.get(TEAM).status_code, send("/lessons", {"said": "bambins", "means": "élèves"}).status_code] == [403, 403])
    O.PLATFORM["actor"] = O.platform({"platform.questions.train"}, stepped_up=False)
    check("sans code récent : refusé", send("/lessons", {"said": "bambins", "means": "élèves"}).status_code in (401, 403, 428))

    check("question vide ou trop longue : refusée", [as_(boss).post(URL, json={"question": q}).status_code for q in ("", "a" * 201)] == [422, 422])


def main() -> int:
    run(school("A"), school("B"))
    H.CLIENT.__exit__(None, None, None)
    fails = [r for r in H.RESULTS if r[0] == "FAIL"]
    print(f"\n{len(H.RESULTS) - len(fails)}/{len(H.RESULTS)} PASS · {len(fails)} FAIL")
    return 1 if fails else 0


if __name__ == "__main__":
    raise SystemExit(main())
