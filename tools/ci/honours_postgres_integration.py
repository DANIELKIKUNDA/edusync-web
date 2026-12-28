"""Palmarès and best pupils of a section — real HTTP, real sign-ins, real PostgreSQL (owner, 2026-12-27).

    python tools/local/isolated_db.py env <db> -- ../.venv/Scripts/python.exe ../tools/ci/honours_postgres_integration.py
CI=true, localhost only. Exits 1 on any FAIL."""
from __future__ import annotations

import io
import sys
from datetime import date
from pathlib import Path
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parent))
from bulletin_robot_seed import ENGINE, school_with_a_palmares, sql  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from pypdf import PdfReader  # noqa: E402

from edusync.adapters.organisation_evolution_read_model import PostgresSchoolYears  # noqa: E402
from edusync.adapters.organisation_palmares_read_model import PostgresSchoolPalmares  # noqa: E402
from edusync.adapters.organisation_work_read_model import PostgresSchoolWorks  # noqa: E402
from edusync.adapters.postgres_parent_reminders import school_days  # noqa: E402
from edusync.bootstrap.app import create_app  # noqa: E402
from edusync.modules.organisations.application.evolution import EvolutionQueries  # noqa: E402
from edusync.modules.organisations.application.schooling import ResultQueries  # noqa: E402
from edusync.modules.organisations.application.work import WorkQueries  # noqa: E402
from edusync.modules.organisations.domain.members import RESPONSIBLE, OrganisationActor  # noqa: E402
from edusync.modules.organisations.domain.organisation import PRIVATE  # noqa: E402
from edusync.modules.organisations.domain.policy import Policy  # noqa: E402
from edusync.modules.school_modules.domain.catalog import PEDAGOGY  # noqa: E402

RESULTS: list[bool] = []
BASE = "/api/v1/pedagogy/honours"


def check(what: str, ok: bool, seen: object = "") -> None:
    RESULTS.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + what + ("" if ok else f"  -> {str(seen)[:400]}"))


class Person:
    def __init__(self, app, account: dict):
        self.http = TestClient(app, raise_server_exceptions=False)
        r = self.http.post("/api/v1/auth/login", json=account)
        self.head = {"Authorization": f"Bearer {r.json().get('access_token')}"}

    def get(self, path: str, **params):
        return self.http.get(BASE + path, params=params, headers=self.head)


def words(answer) -> str:
    return "\n".join(p.extract_text() for p in PdfReader(io.BytesIO(answer.content)).pages) if answer.content[:5] == b"%PDF-" else answer.text


def organisation(services, own: dict) -> None:
    """The same school seen by its organisation: the two can never disagree."""
    school = one_school()

    class Portfolio:
        def schools(self, _organisation, q=None): return [school]
        def school(self, _organisation, school_id): return school if school_id == school["id"] else None
    actor = OrganisationActor(user_id=uuid4(), organisation_id=uuid4(), organisation_code="G", organisation_name="Groupe", role=RESPONSIBLE, policy=Policy.model(PRIVATE))
    read = ResultQueries(Portfolio(), PostgresSchoolPalmares(services.tenant_db), actor, date.today())
    d, counts = read.whole("SECONDAIRE", "TG"), own["counts"]
    check("organisation : mêmes sommes et mêmes meilleurs que l'école", (d["total"]["passed"], d["total"]["taking_part"]) == (counts["passed"]["total"] + counts["passed_after"]["total"], counts["taking_part"]["total"])
          and [(x["place"], x["name"]) for x in d["best"]] == [(x["place"], x["name"]) for x in own["best"]], d["total"])
    check("par niveau, par option, et la classe pas encore proclamée", d["by_level"][0]["label"] != "Niveau non précisé par l’école" and len(d["by_option"]) == 2 and d["total"]["waiting_classes"] == 1, d["by_level"])
    check("seulement les sections à points et les périodes proclamées", [(s["code"], [c["code"] for c in s["columns"]]) for s in d["sections"]] == [("PRIMAIRE", ["P1", "TG"]), ("SECONDAIRE", ["P1", "TG"])], d["sections"])


    beside = EvolutionQueries(Portfolio(), PostgresSchoolYears(services.tenant_db), actor, date.today())
    e = beside.school(school["id"]); t, primary = e["total"], next(x for x in e["by_section"] if x["code"] == "PRIMAIRE")
    check("d'une année à l'autre : les deux années de la base", e["missing"] is None and e["years"] == [{"last": "2025-2026", "now": "2026-2027"}] and (primary["pupils_last"], primary["pupils"], t["pupils"]) == (17, 14, own_enrolled(school["id"])), t)
    check("les abandons de l'an passé s'arrêtent au même jour de l'année", (primary["dropouts_same_day"], primary["dropouts_last_year"], primary["dropouts"]) == (1, 2, 0), primary)      # this year's two have no dated event in this seed: « Effectifs » does not count them either
    check("attendus : ceux de 4e restés jusqu'à la fin, jamais ceux de 6e", (primary["expected"], primary["back"], primary["not_back"], primary["new"]) == (10, 8, 2, 6), primary)
    r = beside.results(school["id"], None, None)
    check("la réussite sur la même période, proclamée les deux années", [(s["code"], [c["code"] for c in s["columns"]]) for s in r["sections"]] == [("PRIMAIRE", ["TG"])] and (r["total"]["rate"], r["total"]["rate_last"]) == (83.3, 73.3), r)


def work(services) -> None:
    """The follow-up of the schools on real lists and real calls: a pupil is in danger with both signs, never for a day sent home for fees."""
    school = one_school()

    class Portfolio:
        def schools(self, _organisation, q=None): return [school]
    actor = OrganisationActor(user_id=uuid4(), organisation_id=uuid4(), organisation_code="G", organisation_name="Groupe", role=RESPONSIBLE, policy=Policy.model(PRIVATE))
    read = WorkQueries(Portfolio(), PostgresSchoolWorks(services.tenant_db), actor, date.today())
    before = read.whole()["by_school"][0]
    tasks = {t["code"]: t for t in before["tasks"]}
    check("suivi : dossiers, niveaux et titulaires comptés", {"PHONES", "BIRTHS", "LEVELS", "TITULARS"} <= set(tasks) and all(t["done"] <= t["total"] for t in tasks.values()) and tasks["PHONES"]["total"] == before["danger"]["pupils"], tasks)
    check("sans appel : personne en danger, les échecs restent comptés", (before["danger"]["both"], before["danger"]["absent"]) == (0, 0) and before["danger"]["failing"] >= 5, before["danger"])
    with ENGINE.begin() as c:
        days = school_days(c, school["id"], calls=True)
        missed = days.open_days(days.year_start, date.today())[-3:]
        year = sql(c, "SELECT id FROM academic_years WHERE school_id=:s AND status='ACTIVE'", s=school["id"]).scalar_one()
        room = sql(c, """SELECT p.class_id,p.snapshot->'results' FROM pedagogy_proclamations p JOIN school_classes k ON k.id=p.class_id JOIN school_sections x ON x.id=k.section_id
                         WHERE p.school_id=:s AND p.academic_year_id=:y AND p.status='PROCLAIMED' AND p.column_code='TG' AND x.code='PRIMAIRE' AND jsonb_path_exists(p.snapshot,'$.results[*] ? (@.success == false)')
                         ORDER BY k.label LIMIT 1""", s=school["id"], y=year).one()
        who = sql(c, "SELECT user_id FROM school_memberships WHERE school_id=:s LIMIT 1", s=school["id"]).scalar_one()
        here = {str(r[0]) for r in sql(c, "SELECT e.student_id FROM enrollments e JOIN students st ON st.id=e.student_id WHERE e.class_id=:c AND e.status='VALIDATED' AND st.status='ACTIVE'", c=room[0])}
        failed = [r["student_id"] for r in room[1] if r["success"] is False and r["student_id"] in here]
        passed = [r["student_id"] for r in room[1] if r["success"] is True and r["student_id"] in here]
        for day in missed:
            roll = uuid4()
            sql(c, "INSERT INTO attendance_rolls(id,school_id,academic_year_id,class_id,day,moment,taken_by,taken_at) VALUES(:i,:s,:y,:c,:d,'ENTRY',:u,now())", u=who, i=roll, s=school["id"], y=year, c=room[0], d=day)
            for pupil in (failed[0], passed[0]):
                sql(c, "INSERT INTO attendance_marks(roll_id,school_id,student_id,status) VALUES(:r,:s,:p,'ABSENT')", r=roll, s=school["id"], p=pupil)
    d = read.whole()["by_school"][0]["danger"]
    check("absent et en échec : en danger ; absent seulement : à part", (d["both"], d["absent"], d["failing"]) == (1, 1, before["danger"]["failing"] - 1), d)
    with ENGINE.begin() as c:
        sql(c, "INSERT INTO attendance_excuses(school_id,student_id,starts_on,ends_on,reason,created_by) VALUES(:s,:p,:a,:b,'FEES',:u)", s=school["id"], u=who, p=failed[0], a=missed[0], b=missed[-1])
    d = read.whole()["by_school"][0]["danger"]
    check("renvoyé pour les frais : plus en danger", (d["both"], d["absent"], d["failing"]) == (0, 1, before["danger"]["failing"]), d)
    check("aucun nom ni identifiant d'élève", failed[0] not in str(read.whole()))


def own_enrolled(school_id) -> int:
    with ENGINE.begin() as c:
        return sql(c, "SELECT count(*) FROM enrollments e JOIN academic_years y ON y.id=e.academic_year_id WHERE e.school_id=:s AND y.status='ACTIVE' AND e.status<>'CANCELLED'", s=school_id).scalar_one()


def one_school() -> dict:
    with ENGINE.begin() as c:
        row = sql(c, "SELECT id,name FROM schools WHERE code LIKE 'PALMARES-%' ORDER BY created_at DESC LIMIT 1").one()
    return {"id": row[0], "name": row[1], "modules": (PEDAGOGY,)}


def main() -> int:
    with ENGINE.begin() as c:
        sql(c, "DELETE FROM users WHERE email LIKE 'robot-pl-%' AND NOT EXISTS (SELECT 1 FROM school_memberships m WHERE m.user_id=users.id)")
        accounts = school_with_a_palmares(c)
    with TestClient(create_app()) as started:
        admin, prefet, teacher = (Person(started.app, accounts[k]) for k in ("pl_admin", "pl_prefet", "pl_teacher"))
        seen = admin.get("/sections").json()
        check("les trois sections, dans l'ordre, chacune à part", [s["code"] for s in seen["items"]] == ["MATERNELLE", "PRIMAIRE", "SECONDAIRE"], seen)
        check("la maternelle n'a que la fin d'année ; le primaire ses trimestres ; le secondaire ses semestres",
              [[c["code"] for c in s["columns"] if c["code"][:3] in ("TG", "TOT")] for s in seen["items"]] == [["TG"], ["TOT_T1", "TOT_T2", "TOT_T3", "TG"], ["TOT_S1", "TOT_S2", "TG"]], seen)
        check("le préfet ne voit que le secondaire", [s["code"] for s in prefet.get("/sections").json()["items"]] == ["SECONDAIRE"])
        check("le préfet n'ouvre pas le primaire, même par l'adresse", prefet.get("/section", section_code="PRIMAIRE").status_code == 403 and prefet.get("/palmares.pdf", section_code="PRIMAIRE").status_code == 403)
        check("un enseignant n'a pas le palmarès", {teacher.get(p, section_code="PRIMAIRE").status_code for p in ("/sections", "/section", "/palmares.pdf", "/best.pdf")} == {403})

        p = admin.get("/section", section_code="PRIMAIRE").json()
        check("primaire : 14 inscrits, 2 abandons, 10 réussites, 2 échecs", [p["counts"][k]["total"] for k in ("enrolled", "left", "passed", "failed")] == [14, 2, 10, 2], p["counts"])
        check("les meilleurs des deux classes ensemble ; à égalité, la même place", [(x["place"], x["class"], x["percent"]) for x in p["best"][:4]] == [(1, "5e B", "91,0"), (2, "5e A", "84,0"), (3, "5e A", "77,0"), (3, "5e A", "77,0")], p["best"][:4])
        check("le primaire n'a pas d'option", p["groups"] == [])

        s = prefet.get("/section", section_code="SECONDAIRE").json()
        check("secondaire : le conseil décide avant le pourcentage (1 admis après repêchage)", [s["counts"][k]["total"] for k in ("passed", "passed_after", "failed")] == [9, 1, 3], s["counts"])
        check("les meilleurs par option", [(g["label"], g["best"][0]["percent"]) for g in s["groups"]] == [("Option A", "88,0"), ("Option B", "82,0")], s["groups"])
        check("la classe pas encore proclamée est nommée, jamais comptée", [c["why"] for c in s["classes"] if not c["ready"]] == ["Résultats pas encore proclamés"], [c["label"] for c in s["classes"]])
        check("une période sans proclamation : rien à compter", prefet.get("/section", section_code="SECONDAIRE", column="P2").json()["counts"]["enrolled"]["total"] == 0)
        check("une période du primaire est refusée au secondaire", prefet.get("/section", section_code="SECONDAIRE", column="TOT_T1").status_code == 422)

        organisation(started.app.state.services, s)
        work(started.app.state.services)

        m = admin.get("/section", section_code="MATERNELLE").json()
        check("maternelle : 12 ont terminé, 1 abandon, aucune place", [m["counts"][k]["total"] for k in ("taking_part", "left")] == [12, 1] and m["best"] == [], m["counts"])

        r = prefet.get("/palmares.pdf", section_code="SECONDAIRE"); t = words(r)
        check("palmarès du secondaire : entête de l'État, identité, classes, repêchage, titulaire, signataire",
              r.status_code == 200 and all(w in t for w in ("RÉPUBLIQUE DÉMOCRATIQUE DU CONGO", "SECTION SECONDAIRE", "HAUT-KATANGA 1", "7-710626", "4e Option A", "Mathématiques", "Robot Teacher", "Préfet des études", "Clôture du palmarès")), t[:300])
        check("chaque section seule : aucun élève du primaire", "5e A" not in t)
        r = prefet.get("/best.pdf", section_code="SECONDAIRE", column="P1"); t = words(r)
        check("tableau d'honneur de la 1re période, par option", r.status_code == 200 and "TABLEAU D’HONNEUR DE LA 1ère PÉRIODE" in t and "Les meilleurs — Option B" in t, t[:300])
        check("palmarès de la maternelle, sans tableau d'honneur", admin.get("/palmares.pdf", section_code="MATERNELLE").status_code == 200 and admin.get("/best.pdf", section_code="MATERNELLE").status_code == 409)
    print(f"\n{sum(RESULTS)}/{len(RESULTS)} PASS · {len(RESULTS) - sum(RESULTS)} FAIL")
    return 0 if all(RESULTS) else 1


if __name__ == "__main__":
    raise SystemExit(main())
