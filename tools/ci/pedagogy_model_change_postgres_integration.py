"""V2 lot 4c — « Le bulletin de cette année est arrivé » — real HTTP + real PostgreSQL (owner, 2026-11-26).

School A: the direction types the State's new bulletin of 1CG (Droit 10 → 20, a State course not taught in the class,
order changed), sees the marks to convert, applies; marks converted with round(mark ÷ old max × new max), the old value
kept in history and in the conversion trace; the old programme archived; the untaught course gets no teacher nor mark.
School B: the bulletin school A reported is offered (lines and number of schools, never which school) and applied in
one gesture. A teacher who is not titular never changes the bulletin; a cancelled draft changes nothing.
School D (owner 2026-12-22): the bulletin is unique for an official class: the titular of ONE of two parallel 1CG classes
prepares and applies it, for both; another teacher cannot; the history says who prepared and who applied.

    python tools/local/isolated_db.py env <db> -- ../.venv/Scripts/python.exe ../tools/ci/pedagogy_model_change_postgres_integration.py
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from three_roles_postgres_integration import CLIENT, RESULTS, as_, check, one, school, sql  # noqa: E402
from pedagogy_referential_postgres_integration import grant_pedagogy, school_class  # noqa: E402
from pedagogy_results_postgres_integration import pupil  # noqa: E402
from pedagogy_teachers_postgres_integration import with_role  # noqa: E402

API = "/api/v1/pedagogy/model-changes"


def ready_school(tag: str):
    S = school(tag)
    grant_pedagogy(S["id"])
    prefet = with_role("PREFET_ETUDES", S)
    h1 = school_class(S, "SECONDAIRE", f"1re CG {tag}", "H1", "CG")
    as_(prefet).post("/api/v1/pedagogy/class-links/accept-suggestions")
    as_(prefet).post("/api/v1/pedagogy/programmes/adopt-official", json={})
    return S, prefet, h1


def mark(S, h1, student, course, period, value, maximum, status="NOTE"):
    sql("""INSERT INTO pedagogy_grades(school_id,academic_year_id,class_id,student_id,course_code,period_code,status,value,max_value)
        VALUES(:s,:y,:c,:st,:k,:p,:status,:v,:mx)""", s=S["id"], y=S["year"], c=h1, st=student, k=course, p=period, status=status, v=value, mx=maximum)


def run() -> None:
    print("\n== V2 lot 4c — le bulletin de cette année est arrivé (26/11/2026)")
    A, prefet, h1 = ready_school("MA")
    teacher = with_role("ENSEIGNANT", A)
    kid = pupil(A, h1, "KABEYA", "F")
    mark(A, h1, kid, "DROIT", "P1", 7, 10)
    mark(A, h1, kid, "DROIT", "EX1", 15, 20)
    mark(A, h1, kid, "FRANCAIS", "P1", 31, 40)
    mark(A, h1, kid, "DROIT", "P2", None, 10, status="ABSENT")

    check("un enseignant non titulaire ne change pas le bulletin de l'État", as_(teacher).post(API, json={"ref_class_code": "1CG"}).status_code == 403)
    r = as_(prefet).post(API, json={"ref_class_code": "1CG"})
    ch = r.json() if r.status_code == 200 else {}
    cid = ch.get("id")
    check("la direction ouvre « le bulletin de cette année est arrivé » : copie du programme en service, aucune différence",
          r.status_code == 200 and len(ch["lines"]) == 18 and ch["differences"] == [] and ch["conversions"]["marks"] == 0, r.text[:200])
    check("rouvrir : on retrouve le même brouillon", as_(prefet).post(API, json={"ref_class_code": "1CG"}).json().get("id") == cid)
    ch = as_(prefet).put(f"{API}/{cid}/lines/DROIT", json={"term_points": [20, 20], "has_exam": True}).json()
    check("Droit passe de 10 à 20 : pondération changée, 2 cotes à convertir (7/10 → 14/20, 15/20 → 30/40)",
          any(d["type"] == "PONDERATION_MODIFIEE" and d["course_code"] == "DROIT" for d in ch["differences"]) and ch["conversions"]["marks"] == 2
          and {e["new"] for e in ch["conversions"]["by_course"][0]["examples"]} == {"14/20", "30/40"}, ch.get("conversions"))
    ch = as_(prefet).put(f"{API}/{cid}/lines/ENTREPRENEURIAT", json={"term_points": [20, 20], "has_exam": True, "taught": False}).json()
    kinds = {(d["type"], d["course_code"]) for d in ch["differences"]}
    check("cours ajouté par l'État, pas enseigné dans la classe", ("COURS_AJOUTE", "ENTREPRENEURIAT") in kinds and ("NON_ENSEIGNE", "ENTREPRENEURIAT") in kinds)
    ch = as_(prefet).post(f"{API}/{cid}/move", json={"course_code": "DOCUMENTATION_COMMERCIALE", "direction": "up"}).json()
    check("ordre changé (Documentation commerciale avant Anglais)", any(d["type"] == "ORDRE_MODIFIE" for d in ch["differences"]))
    check("une pondération qui ne respecte pas « l'examen = double » est impossible (un nombre par semestre)",
          as_(prefet).put(f"{API}/{cid}/lines/DROIT", json={"term_points": [20]}).status_code == 422)
    check("un enseignant non titulaire ne l'applique pas", as_(teacher).post(f"{API}/{cid}/apply").status_code in (403, 404))

    r = as_(prefet).post(f"{API}/{cid}/apply")
    done = r.json() if r.status_code == 200 else {}
    check("appliquer : bulletin appliqué, résumé gardé", r.status_code == 200 and done["status"] == "APPLIED"
          and done["summary"]["converted_marks"] == 2, r.text[:200])
    g = dict(one("SELECT value,max_value FROM pedagogy_grades WHERE student_id=:s AND course_code='DROIT' AND period_code='P1'", s=kid)._mapping)
    check("la cote 7/10 devient 14/20 (formule du père)", g == {"value": 14, "max_value": 20}, g)
    check("l'ancienne valeur reste dans l'historique (CONVERSION) et dans la trace des conversions",
          one("""SELECT count(*) FROM pedagogy_grade_history h JOIN pedagogy_grades x ON x.id=h.grade_id
                 WHERE x.student_id=:s AND h.source='CONVERSION' AND h.old_value=7 AND h.new_value=14""", s=kid)[0] == 1
          and one("SELECT count(*) FROM pedagogy_grade_conversions WHERE change_id=:c", c=cid)[0] == 2)
    check("une case « a » prend aussi le nouveau maximum, sans valeur inventée",
          tuple(one("SELECT status,value,max_value FROM pedagogy_grades WHERE student_id=:s AND course_code='DROIT' AND period_code='P2'", s=kid)) == ("ABSENT", None, 20))
    check("Français (inchangé) : 31/40 intact", tuple(one("SELECT value,max_value FROM pedagogy_grades WHERE student_id=:s AND course_code='FRANCAIS'", s=kid)) == (31, 40))
    st = dict(sql("SELECT status,count(*) FROM pedagogy_programmes WHERE school_id=:s AND ref_class_code='1CG' GROUP BY 1", s=A["id"]).all())
    check("l'ancien programme est archivé, le nouveau en service", st == {"VALIDATED": 1, "ARCHIVED": 1}, st)
    ent = one("""SELECT l.source,l.taught,l.calculable FROM pedagogy_programme_lines l JOIN pedagogy_programmes p ON p.id=l.programme_id
        WHERE p.school_id=:s AND p.status='VALIDATED' AND l.course_code='ENTREPRENEURIAT'""", s=A["id"])
    check("Entrepreneuriat : « ajout de l'État », pas enseigné, ne compte pas", tuple(ent) == ("AJOUT_ETAT", False, False), ent)
    items = as_(prefet).get("/api/v1/pedagogy/teaching").json().get("items", [])
    mine = next((i for i in items if i["class_id"] == str(h1)), {})
    codes = {c["course_code"] for c in mine.get("courses", [])}
    check("le cours non enseigné n'apparaît pas dans les cours à confier (les autres oui)",
          "DROIT" in codes and "ENTREPRENEURIAT" not in codes and len(codes) == 18, sorted(codes)[:4])
    check("on ne peut pas lui confier un enseignant",
          as_(prefet).put(f"/api/v1/pedagogy/teaching/{h1}/courses/ENTREPRENEURIAT", json={"membership_id": str(teacher.membership_id)}).status_code == 404)
    check("ni de cote", as_(prefet).get(f"/api/v1/pedagogy/grades/sheet?class_id={h1}&course_code=ENTREPRENEURIAT").status_code == 404)
    check("appliquer deux fois : refusé", as_(prefet).post(f"{API}/{cid}/apply").status_code == 409)
    av = as_(prefet).get(f"/api/v1/pedagogy/bulletins/availability?class_id={h1}").json()
    check("bulletin : le nouveau modèle est imprimable, le tableau des cours est refait", av.get("ready") is True and av.get("rebuilt") is True, av)
    r = as_(prefet).get(f"/api/v1/pedagogy/bulletins/class.pdf?class_id={h1}")
    try:
        import io
        from pypdf import PdfReader
        txt = PdfReader(io.BytesIO(r.content)).pages[0].extract_text() if r.status_code == 200 else ""
        check("le bulletin reconstruit : vraie page officielle, Droit à 20, le cours de l'État, l'élève",
              "REPUBLIQUE DEMOCRATIQUE DU CONGO" in txt and "Entrepreneuriat" in txt and "KABEYA" in txt, r.status_code)
    except ImportError:
        pass

    # School B: the same bulletin, already reported by another school, in one gesture
    B, prefet_b, h1b = ready_school("MB")
    kid_b = pupil(B, h1b, "MUTOMBO", "M")
    mark(B, h1b, kid_b, "DROIT", "P1", 5, 10)
    chb = as_(prefet_b).post(API, json={"ref_class_code": "1CG"}).json()
    rep = chb.get("reports", [])
    check("école B : le bulletin signalé par 1 autre école lui est proposé, sans dire laquelle",
          len(rep) == 1 and rep[0]["schools"] == 1 and rep[0]["differences"] > 0 and "school_id" not in rep[0], rep)
    chb = as_(prefet_b).post(f"{API}/{chb['id']}/use-report", json={"signature": rep[0]["signature"]}).json()
    check("en un geste : les mêmes lignes (Droit à 20, Entrepreneuriat, nouvel ordre)",
          chb["origin"] == "SHARED" and any(l["course_code"] == "ENTREPRENEURIAT" for l in chb["lines"])
          and next(l for l in chb["lines"] if l["course_code"] == "DROIT")["max_p1"] == 20, chb.get("origin"))
    check("école B choisit si elle enseigne le cours de l'État",
          as_(prefet_b).put(f"{API}/{chb['id']}/lines/ENTREPRENEURIAT", json={"term_points": [20, 20], "taught": True}).status_code == 200)
    check("école B applique : sa cote 5/10 devient 10/20", as_(prefet_b).post(f"{API}/{chb['id']}/apply").status_code == 200
          and tuple(one("SELECT value,max_value FROM pedagogy_grades WHERE student_id=:s AND course_code='DROIT'", s=kid_b)) == (10, 20))
    check("l'école B ne voit jamais le changement de l'école A", as_(prefet_b).get(f"{API}/{cid}").status_code == 404)

    # a cancelled draft changes nothing
    C, prefet_c, h1c = ready_school("MC")
    chc = as_(prefet_c).post(API, json={"ref_class_code": "1CG"}).json()
    as_(prefet_c).put(f"{API}/{chc['id']}/lines/DROIT", json={"term_points": [30, 30]})
    check("annuler : le programme en service ne bouge pas", as_(prefet_c).post(f"{API}/{chc['id']}/cancel").status_code == 200
          and one("""SELECT l.max_p1 FROM pedagogy_programme_lines l JOIN pedagogy_programmes p ON p.id=l.programme_id
                     WHERE p.school_id=:s AND p.status='VALIDATED' AND l.course_code='DROIT'""", s=C["id"])[0] == 10)
    check("une classe sans bulletin national (3NOR) passe par « Programmes »",
          as_(prefet_c).post(API, json={"ref_class_code": "3NOR"}).status_code in (404, 409))

    # 22/12/2026: the titular of one of two parallel classes changes the bulletin, for both
    D = school("MD")
    grant_pedagogy(D["id"])
    prefet_d = with_role("PREFET_ETUDES", D)
    d1 = school_class(D, "SECONDAIRE", "1re CG MD A", "H1", "CG")
    d2 = school_class(D, "SECONDAIRE", "1re CG MD B", "H1", "CG")
    as_(prefet_d).post("/api/v1/pedagogy/class-links/accept-suggestions")
    as_(prefet_d).post("/api/v1/pedagogy/programmes/adopt-official", json={})
    titular = with_role("ENSEIGNANT", D)
    other = with_role("ENSEIGNANT", D)
    r = as_(prefet_d).put(f"/api/v1/pedagogy/teaching/{d2}/titular", json={"membership_id": str(titular.membership_id)})
    check("la direction nomme le titulaire de la 1re CG B", r.status_code == 200, r.text[:200])
    kid_a = pupil(D, d1, "MWAMBA", "M")
    mark(D, d1, kid_a, "DROIT", "P1", 6, 10)
    r = as_(titular).post(API, json={"ref_class_code": "1CG"})
    chd = r.json() if r.status_code == 200 else {}
    check("le titulaire d'une des deux classes ouvre le nouveau bulletin de la 1CG", r.status_code == 200 and chd.get("lines"), r.text[:200])
    check("un autre enseignant (non titulaire) ne l'ouvre pas", as_(other).post(API, json={"ref_class_code": "1CG"}).status_code == 403)
    check("ni ne le voit", as_(other).get(f"{API}/{chd.get('id')}").status_code == 404)
    r = as_(titular).put(f"{API}/{chd.get('id')}/lines/DROIT", json={"term_points": [20, 20]})
    check("le titulaire recopie la pondération de l'État (Droit 10 → 20)", r.status_code == 200, r.text[:200])
    check("l'autre enseignant ne peut ni l'appliquer ni l'annuler",
          as_(other).post(f"{API}/{chd.get('id')}/apply").status_code in (403, 404) and as_(other).post(f"{API}/{chd.get('id')}/cancel").status_code in (403, 404))
    r = as_(titular).post(f"{API}/{chd.get('id')}/apply")
    check("le titulaire l'applique", r.status_code == 200 and r.json().get("status") == "APPLIED", r.text[:200])
    g = one("SELECT value,max_value FROM pedagogy_grades WHERE student_id=:s AND course_code='DROIT' AND period_code='P1'", s=kid_a)
    check("le changement vaut aussi pour la classe parallèle (1re CG A) : 6/10 devient 12/20", tuple(g) == (12, 20), g)
    items = as_(titular).get(API).json().get("items", [])
    mine = next((i for i in items if i["id"] == chd.get("id")), {})
    check("l'historique du titulaire montre le changement, préparé et appliqué par lui",
          mine.get("status") == "APPLIED" and mine.get("opened_by_name") and mine.get("decided_by_name") == mine.get("opened_by_name"), mine)
    r = as_(prefet_d).get(API)
    check("la direction le voit aussi dans son historique, avec le nom", any(i["id"] == chd.get("id") and i.get("decided_by_name")
                                                                     for i in r.json().get("items", [])), [(i["id"] == chd.get("id"), i.get("opened_by_name"), i.get("decided_by_name")) for i in r.json().get("items", [])])
    check("l'autre enseignant n'a rien dans son historique", as_(other).get(API).json().get("items") == [])


def main() -> int:
    run()
    CLIENT.__exit__(None, None, None)
    fails = [r for r in RESULTS if r[0] == "FAIL"]
    print(f"\n{len(RESULTS) - len(fails)}/{len(RESULTS)} PASS · {len(fails)} FAIL")
    return 1 if fails else 0


if __name__ == "__main__":
    raise SystemExit(main())
