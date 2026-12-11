"""Documents of the Pédagogie without network (owner, 2026-12-11, option A) — real HTTP + real PostgreSQL.

The offline copy of each document is the very same PDF as the normal printing (same function, same rights), returned as
JSON for the device: bulletins of the class, proclamation list, fiche E13 (4e only), fiche des points.

    python tools/local/isolated_db.py env <db> -- ../.venv/Scripts/python.exe ../tools/ci/pedagogy_documents_offline_postgres_integration.py
"""
from __future__ import annotations

import base64
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from three_roles_postgres_integration import CLIENT, RESULTS, as_, check, school, sql  # noqa: E402
from pedagogy_referential_postgres_integration import grant_pedagogy, school_class  # noqa: E402
from pedagogy_results_postgres_integration import pupil, sql_all  # noqa: E402
from pedagogy_teachers_postgres_integration import with_role  # noqa: E402


def run() -> None:
    print("\n== Documents de la Pédagogie sans réseau — copies préparées à l'avance (11/12/2026)")
    A = school("A")
    grant_pedagogy(A["id"])
    prefet = with_role("PREFET_ETUDES", A)
    h = school_class(A, "SECONDAIRE", "1re CG O", "H1", "CG")
    as_(prefet).post("/api/v1/pedagogy/class-links/accept-suggestions")
    as_(prefet).post("/api/v1/pedagogy/programmes/adopt-official", json={})
    for cal in as_(prefet).get("/api/v1/pedagogy/calendars").json()["calendars"]:
        as_(prefet).put(f"/api/v1/pedagogy/calendars/{cal['structure']}", json={"periods": [{k: p[k] for k in ("code", "starts_on", "ends_on")} for p in cal["periods"]]})
        as_(prefet).post(f"/api/v1/pedagogy/calendars/{cal['structure']}/validate")
    titular, other = with_role("ENSEIGNANT", A), with_role("ENSEIGNANT", A)
    as_(prefet).put(f"/api/v1/pedagogy/teaching/{h}/titular", json={"membership_id": str(titular.membership_id)})
    kids = [pupil(A, h, n, g) for n, g in (("AMANI", "F"), ("BORA", "M"))]
    lines = sql_all(A, h)
    for sid in kids:
        for code, _, mx in lines:
            sql("""INSERT INTO pedagogy_grades(school_id,academic_year_id,class_id,student_id,course_code,period_code,status,value,max_value)
                VALUES(:s,:y,:c,:st,:k,'P1','NOTE',:v,:mx)""", s=A["id"], y=A["year"], c=h, st=sid, k=code, v=int(mx) * 3 // 4, mx=mx)
    copy = lambda who, **q: as_(who).get("/api/v1/pedagogy/documents/offline-copy", params={"class_id": str(h), **q})
    is_pdf = lambda r: r.status_code == 200 and base64.b64decode(r.json()["data"])[:5] == b"%PDF-" and r.json()["filename"].endswith(".pdf")
    r = copy(titular, kind="bulletins")
    check("copie hors ligne des bulletins de la classe : le vrai PDF, avec son nom", is_pdf(r), (r.status_code, r.text[:160]))
    live = as_(titular).get(f"/api/v1/pedagogy/bulletins/class.pdf?class_id={h}")
    check("identique au PDF imprimé normalement (même nombre de pages)", live.status_code == 200 and live.content.count(b"/Type /Page") == base64.b64decode(r.json()["data"]).count(b"/Type /Page"))
    check("copie de la liste de proclamation", is_pdf(copy(prefet, kind="proclamation", column="P1")))
    check("copie de la fiche des points remplie", is_pdf(copy(titular, kind="points", course_code=lines[0][0], period="P1")))
    check("pas de fiche E13 pour une classe qui n'est pas une 4e", copy(prefet, kind="e13").status_code == 409)
    check("mêmes droits que l'impression : un autre enseignant n'a pas la copie des bulletins", copy(other, kind="bulletins").status_code == 403)
    check("un document inconnu est refusé", copy(prefet, kind="autre").status_code == 422)


def main() -> int:
    run()
    CLIENT.__exit__(None, None, None)
    fails = [r for r in RESULTS if r[0] == "FAIL"]
    print(f"\n{len(RESULTS) - len(fails)}/{len(RESULTS)} PASS · {len(fails)} FAIL")
    return 1 if fails else 0


if __name__ == "__main__":
    raise SystemExit(main())
