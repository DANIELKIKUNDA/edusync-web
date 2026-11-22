"""V2 lot 4a — results of a class and the « FICHE DES POINTS » — real HTTP + real PostgreSQL (owner, 2026-11-22).

Parent project rules: totals computed; a missing mark (never typed, or « a ») makes the pupil NON CLASSÉ with the
missing courses as motive; an abandon is counted apart, out of the ranking; a transferred pupil is no longer in the
class; same total → same place; success from 50 %; statistics by sex. Readers: the direction and the titular only.
« d » (dispensé) no longer exists. The printable sheet is the validated paper model, whole year, computed totals.

    python tools/local/isolated_db.py env <db> -- ../.venv/Scripts/python.exe ../tools/ci/pedagogy_results_postgres_integration.py
"""
from __future__ import annotations

import io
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
    CLIENT.__exit__(None, None, None)
    fails = [r for r in RESULTS if r[0] == "FAIL"]
    print(f"\n{len(RESULTS) - len(fails)}/{len(RESULTS)} PASS · {len(fails)} FAIL")
    return 1 if fails else 0


if __name__ == "__main__":
    raise SystemExit(main())
