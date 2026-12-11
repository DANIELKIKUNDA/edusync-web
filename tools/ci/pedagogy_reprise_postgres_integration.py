"""« Reprise en cours d'année » — real HTTP + real PostgreSQL (owner, 2026-12-11).

Owner's rules: the titular of the class and the direction recopy the paper bulletins pupil by pupil; only periods already
over; only empty cells (a mark already in EduSync is never replaced); each mark recopied is traced (origin REPRISE); the
same cell replayed from a phone without network changes nothing.

    python tools/local/isolated_db.py env <db> -- ../.venv/Scripts/python.exe ../tools/ci/pedagogy_reprise_postgres_integration.py
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from three_roles_postgres_integration import CLIENT, RESULTS, as_, check, one, school, sql  # noqa: E402
from pedagogy_referential_postgres_integration import grant_pedagogy, school_class  # noqa: E402
from pedagogy_results_postgres_integration import pupil  # noqa: E402
from pedagogy_teachers_postgres_integration import with_role  # noqa: E402


def run() -> None:
    print("\n== Reprise en cours d'année — bulletins papier recopiés élève par élève (11/12/2026)")
    A = school("A")
    grant_pedagogy(A["id"])
    prefet = with_role("PREFET_ETUDES", A)
    h = school_class(A, "SECONDAIRE", "1re CG R", "H1", "CG")
    as_(prefet).post("/api/v1/pedagogy/class-links/accept-suggestions")
    as_(prefet).post("/api/v1/pedagogy/programmes/adopt-official", json={})
    for cal in as_(prefet).get("/api/v1/pedagogy/calendars").json()["calendars"]:
        as_(prefet).put(f"/api/v1/pedagogy/calendars/{cal['structure']}", json={"periods": [{k: p[k] for k in ("code", "starts_on", "ends_on")} for p in cal["periods"]]})
        as_(prefet).post(f"/api/v1/pedagogy/calendars/{cal['structure']}/validate")
    titular, other = with_role("ENSEIGNANT", A), with_role("ENSEIGNANT", A)
    as_(prefet).put(f"/api/v1/pedagogy/teaching/{h}/titular", json={"membership_id": str(titular.membership_id)})
    amani, bora = pupil(A, h, "AMANI", "F"), pupil(A, h, "BORA", "M")

    v = as_(titular).get(f"/api/v1/pedagogy/reprise?class_id={h}")
    data = v.json() if v.status_code == 200 else {}
    check("le titulaire ouvre la reprise : périodes passées, cours dans l'ordre officiel, élèves", v.status_code == 200 and data["periods"]
          and len(data["courses"]) >= 5 and len(data["pupils"]) == 2, (v.status_code, v.text[:200]))
    check("un autre enseignant ne recopie pas les bulletins de la classe", as_(other).get(f"/api/v1/pedagogy/reprise?class_id={h}").status_code == 403)
    check("la direction de la section peut recopier aussi", as_(prefet).get(f"/api/v1/pedagogy/reprise?class_id={h}").status_code == 200)
    if not data.get("periods"):
        return
    per = data["periods"][0]["code"]
    course = next(c for c in data["courses"] if c["max"].get(per))
    mx = course["max"][per]
    cell = lambda who, st, val, p=per, k=course["code"]: as_(who).put("/api/v1/pedagogy/reprise/cell", json={
        "class_id": str(h), "student_id": st, "course_code": k, "period": p, "input": val})
    r = cell(titular, amani, str(mx // 2))
    check("une case vide d'une période finie se recopie", r.status_code == 200 and r.json()["value"] == mx // 2, (r.status_code, r.text[:200]))
    src = one("""SELECT h.source FROM pedagogy_grade_history h JOIN pedagogy_grades g ON g.id=h.grade_id
                 WHERE g.class_id=:c AND g.student_id=:s ORDER BY h.changed_at DESC LIMIT 1""", c=h, s=amani)
    check("la cote recopiée est tracée « REPRISE »", src and src[0] == "REPRISE", src)
    check("rejouée depuis un téléphone sans réseau (même cote) : rien ne change", cell(titular, amani, str(mx // 2)).status_code == 200)
    r = cell(titular, amani, str(mx // 2 - 1))
    check("une cote RECOPIÉE se corrige par la reprise (faute de frappe), tracée à nouveau", r.status_code == 200 and r.json()["value"] == mx // 2 - 1, (r.status_code, r.text[:160]))
    # a mark GIVEN by the course teacher in EduSync is never replaced by the recopy
    as_(prefet).put(f"/api/v1/pedagogy/teaching/{h}/courses/{course['code']}", json={"membership_id": str(other.membership_id)})
    g = as_(other).put("/api/v1/pedagogy/grades/cell", json={"class_id": str(h), "course_code": course["code"], "period": per,
                                                             "student_id": bora, "input": str(mx // 2)})
    r = cell(titular, bora, str(mx // 2 - 1))
    check("une cote donnée par l'enseignant du cours n'est jamais remplacée par la reprise", g.status_code == 200 and r.status_code == 409
          and "ALREADY_GIVEN" in r.text, (g.status_code, r.status_code, r.text[:160]))
    other_course = next(c["code"] for c in data["courses"] if c["code"] != course["code"] and c["max"].get(per))
    check("« a » (absent) se recopie aussi", cell(prefet, bora, "a", k=other_course).status_code == 200)
    check("plus que le maximum : refusé", cell(titular, bora, str(mx + 1), k=next(c["code"] for c in data["courses"] if c["code"] != course["code"] and c["max"].get(per))).status_code == 422)
    future = next((code for code in ("P3", "P4", "EX2") if code not in {p["code"] for p in data["periods"]}), None)
    if future:
        check("une période pas encore finie ne se recopie pas (saisie normale)", cell(titular, bora, "1", p=future).status_code == 409)


def main() -> int:
    run()
    CLIENT.__exit__(None, None, None)
    fails = [r for r in RESULTS if r[0] == "FAIL"]
    print(f"\n{len(RESULTS) - len(fails)}/{len(RESULTS)} PASS · {len(fails)} FAIL")
    return 1 if fails else 0


if __name__ == "__main__":
    raise SystemExit(main())
