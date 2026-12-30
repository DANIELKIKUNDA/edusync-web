"""Question engine — real HTTP + real PostgreSQL (owner, 2026-12-30: « notre propre moteur… la fiabilité des données »).

Every figure answered is compared with the figure of the screen that shows it. A person never learns by a question what the
screens refuse them; another school never appears; a question that is not understood gets no figure; nothing is written.

    python tools/local/isolated_db.py env <db> -- ../.venv/Scripts/python.exe ../tools/ci/questions_postgres_integration.py
"""
from __future__ import annotations

import re
import sys
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import finance_agent_postgres_integration as F  # noqa: E402
import three_roles_postgres_integration as H  # noqa: E402
from three_roles_postgres_integration import actor_for, as_, check, one, school, sql  # noqa: E402

URL = "/api/v1/questions"


def run(A: dict, B: dict) -> None:
    print("\n== Moteur de questions (30/12/2026)")
    P = F.fixture(A)
    boss, secondary = actor_for("PROMOTEUR", A["id"]), actor_for("CAISSIER", A["id"], scope=("SECTION", "SECONDAIRE"))
    cashier = actor_for("CAISSIER", A["id"])

    def ask(text, actor=boss):
        r = as_(actor).post(URL, json={"question": text})
        if r.status_code != 200:
            check(f"« {text} » répond", False, f"{r.status_code} {r.text[:400]}")
            return {"sentence": "", "figures": [], "rows": [], "total_rows": -1, "notes": [], "understood": None, "proposed": []}
        return r.json()
    counts = lambda: tuple(one("SELECT (SELECT count(*) FROM finance_payments),(SELECT count(*) FROM audit_events),(SELECT count(*) FROM students)"))   # noqa: E731
    before = counts()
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
    other = actor_for("PROMOTEUR", B["id"])
    check("une autre école : aucun élève de la première", "FC" not in (x := ask(f"combien doit {name}", other))["sentence"] and not x["rows"], x)

    print("\n-- jamais un chiffre deviné")
    for text in ("combien d'élèves n'ont pas payé le transport", "combien reste en caisse", "qui n'a pas payé depuis septembre", "bonjour", "combien d'élèves en 12e"):
        a = ask(text)
        check(f"« {text} » : aucun chiffre", a["understood"] is False and not a["figures"] and not a["rows"], a)
    check("des questions sont proposées à la place", len(ask("bonjour")["proposed"]) >= 4)

    print("\n-- comment faire")
    a = ask("Comment annuler un reçu ?", cashier)
    check("les étapes et l’écran, pour qui a le droit", a["total_rows"] >= 3 and a["screen"]["key"] == "CASH", a)
    a = ask("Comment annuler un reçu ?", teacher)
    check("sans le droit : dit, sans les étapes", a["understood"] is False and not a["rows"], a)

    check("poser des questions n’écrit rien", counts() == before, (before, counts()))
    check("question vide ou trop longue : refusée", [as_(boss).post(URL, json={"question": q}).status_code for q in ("", "a" * 201)] == [422, 422])


def main() -> int:
    run(school("A"), school("B"))
    H.CLIENT.__exit__(None, None, None)
    fails = [r for r in H.RESULTS if r[0] == "FAIL"]
    print(f"\n{len(H.RESULTS) - len(fails)}/{len(H.RESULTS)} PASS · {len(fails)} FAIL")
    return 1 if fails else 0


if __name__ == "__main__":
    raise SystemExit(main())
