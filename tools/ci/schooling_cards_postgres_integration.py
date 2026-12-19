"""« Élèves & inscriptions » — each card opens exactly what it counts (owner, 2026-12-19). Real HTTP + real PostgreSQL.

    python tools/local/isolated_db.py env <db> -- ../.venv/Scripts/python.exe ../tools/ci/schooling_cards_postgres_integration.py

CI=true, localhost only (three_roles_postgres_integration). Exits 1 on any FAIL.
"""
from __future__ import annotations

import sys
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import three_roles_postgres_integration as H  # noqa: E402
from three_roles_postgres_integration import RUN, actor_for, as_, check, school, sql  # noqa: E402

S = "/api/v1/schooling"


def child(A, n, section="PRIMAIRE", kind="NEW", status="ACTIVE", full=100, year=None, family=None, contact="COMPLETE", agent=None, cls=None):
    sid, st = A["id"], uuid.uuid4()
    if family is None:
        family = uuid.uuid4()
        sql("INSERT INTO families(id,school_id,code,display_name,contact_status) VALUES(:i,:s,:c,:n,:k)", i=family, s=sid, c=f"FC{n}-{RUN}", n=f"Famille {n}", k=contact)
    sql("""INSERT INTO students(id,school_id,family_id,matricule,last_name,middle_name,first_name,gender,status,profile_completeness)
           VALUES(:i,:s,:f,:m,:n,'CARTE','Eleve','F',:st,:p)""", i=st, s=sid, f=family, m=f"CAR{n}-{RUN}", n=f"NOM{n}", st=status, p=full)
    enroll(A, st, section, kind, year, cls)
    if agent:
        sql("INSERT INTO staff_student_links(school_id,staff_id,student_id) VALUES(:s,:a,:st)", s=sid, a=agent, st=st)
    return st, family


def enroll(A, st, section, kind, year=None, cls=None):
    sql("INSERT INTO enrollments(school_id,student_id,academic_year_id,class_id,status,enrollment_kind,enrolled_on) VALUES(:s,:st,:y,:c,'VALIDATED',:k,:d)",
        s=A["id"], st=st, y=year or A["year"], c=cls or A["classes"][section], k=kind, d="2025-09-01" if year else "2026-09-02")


def run(A: dict) -> None:
    print("\n== Cartes du module Élèves & inscriptions (19/12/2026)")
    sid = A["id"]; agents = [uuid.uuid4(), uuid.uuid4()]; old, old_cls = uuid.uuid4(), uuid.uuid4()
    for i, a in enumerate(agents):
        sql("INSERT INTO staff_members(id,school_id,employee_no,last_name) VALUES(:i,:s,:n,'AGENT')", i=a, s=sid, n=f"CA{i}-{RUN}")
    sql("INSERT INTO academic_years(id,school_id,code,label,start_date,end_date,status) VALUES(:i,:s,'2025-2026','2025-2026','2025-09-01','2026-07-01','CLOSED')", i=old, s=sid)
    sql("INSERT INTO school_classes(id,school_id,academic_year_id,section_id,code,label) VALUES(:i,:s,:y,:sec,'PRI-OLD','PRI-OLD')", i=old_cls, s=sid, y=old, sec=A["sections"]["PRIMAIRE"])
    again, fam = child(A, 1, kind="REENROLLMENT", agent=agents[0])
    enroll(A, again, "PRIMAIRE", "NEW", old, old_cls)                                                    # also known last year
    sql("INSERT INTO staff_student_links(school_id,staff_id,student_id) VALUES(:s,:a,:st)", s=sid, a=agents[1], st=again)   # both parents work here
    child(A, 2, family=fam, full=40)
    child(A, 3, kind="TRANSFER_IN", contact="TO_COMPLETE")
    child(A, 4, section="SECONDAIRE", status="ABANDON", contact="TO_COMPLETE", full=30)
    child(A, 5, section="SECONDAIRE", status="TRANSFERRED")
    child(A, 6, section="SECONDAIRE", kind="REENROLLMENT", status="SUSPENDED")
    gone, _ = child(A, 7, year=old, cls=old_cls, contact="TO_COMPLETE", full=10, agent=agents[0])       # last year only: never counted this year

    def lists(actor):
        c = as_(actor); get = lambda p: c.get(f"{S}{p}").json()  # noqa: E731
        s = get("/summary"); pupils = lambda q="": get(f"/students?limit=500{q}")["items"]; fams = lambda q="": get(f"/families?limit=500&enrolled_only=true{q}")["items"]  # noqa: E731
        cards = {"Élèves de l'année": (s["total_students"], pupils()), "Élèves actifs": (s["active_students"], pupils("&status=ACTIVE")), "Nouvelles inscriptions": (s["new_enrollments"], pupils("&kind=NEW")),
                 "Réinscriptions": (s["reenrollments"], pupils("&kind=REENROLLMENT")), "Familles de l'année": (s["families"], fams()), "Enfants d'agents": (s["staff_children"], pupils("&kind=STAFF_CHILD")),
                 "Contacts à compléter": (s["families_to_complete"], fams("&contact_status=TO_COMPLETE")), "Abandons et transferts": (s["abandoned"] + s["transferred"], pupils("&kind=MOVED")),
                 "Dossiers à compléter": (s["profiles_to_complete"], pupils("&kind=TO_COMPLETE"))}
        ov = get("/families/overview"); kpi = lambda m: get(f"/families/kpi/{m}")["items"]  # noqa: E731
        cards["Familles inscrites (onglet Familles)"] = (ov["families"], fams())
        cards["Familles nombreuses (onglet Familles)"] = (ov["large_eligible"], kpi("LARGE_ELIGIBLE"))
        cards["Bénéficiaires (onglet Familles)"] = (ov["beneficiaries"], list({r["student_id"] for r in kpi("BENEFICIARIES")}))
        cards["Enfants du personnel (onglet Familles)"] = (ov["staff_children"], list({r["student_id"] for r in kpi("STAFF_CHILDREN")}))
        return cards
    whole = actor_for("GESTIONNAIRE", sid); primary = actor_for("GESTIONNAIRE", sid, scope=("SECTION", "PRIMAIRE"))
    for who, actor in (("toute l'école", whole), ("section Primaire", primary)):
        for name, (n, rows) in lists(actor).items():
            check(f"{who} — {name} : la carte dit {n}, la liste montre {len(rows)}", n == len(rows), [r.get("matricule", r.get("code")) if isinstance(r, dict) else r for r in rows])
    cards = lists(whole)
    check("valeurs attendues", [cards[k][0] for k in ("Élèves de l'année", "Élèves actifs", "Nouvelles inscriptions", "Réinscriptions", "Enfants d'agents", "Contacts à compléter", "Abandons et transferts")]
          == [8, 5, 6, 2, 1, 2 + cards_base_to_complete(A), 2], {k: v[0] for k, v in cards.items()})
    check("l'élève de l'an passé n'est dans aucune carte de cette année", all(str(gone) != str(r.get("id")) for _, rows in cards.values() for r in rows if isinstance(r, dict)))
    check("la section Primaire ne voit aucun élève du Secondaire", all(r["section_code"] == "PRIMAIRE" for r in as_(primary).get(f"{S}/students?limit=500").json()["items"]))
    f = as_(whole).get(f"{S}/families/{fam}").json()
    check("fiche famille : un enfant inscrit deux années n'y figure qu'une fois, avec sa classe actuelle", len(f["children"]) == 2
          and next(c for c in f["children"] if c["id"] == str(again))["class_label"] == "PRI-1A", f["children"])
    # the card « Contacts à compléter » must be workable: phone, then a responsible → the family leaves the list by itself
    c = as_(actor_for("SECRETARIAT", sid)); todo = c.get(f"{S}/families?enrolled_only=true&contact_status=TO_COMPLETE&limit=500").json()["items"]; one = next(x for x in todo if x["code"].startswith("FC3-"))
    before = c.get(f"{S}/summary").json()["families_to_complete"]; H_ = lambda **k: {"Idempotency-Key": uuid.uuid4().hex, **k}  # noqa: E731
    r = c.patch(f"{S}/families/{one['id']}", headers=H_(**{"If-Match": str(one["version"])}), json={"phone": "0990000001"})
    check("téléphone enregistré ; sans responsable le contact reste à compléter", r.status_code == 200 and r.json()["contact_status"] == "TO_COMPLETE", r.text[:200])
    r = c.post(f"{S}/families/{one['id']}/guardians", headers=H_(), json={"full_name": "PAPA CARTE", "role": "PERE", "phone": "0990000001", "is_primary": True})
    check("responsable ajouté : la famille quitte la liste et la carte diminue de 1", r.status_code == 201 and c.get(f"{S}/summary").json()["families_to_complete"] == before - 1
          and c.get(f"{S}/families/{one['id']}").json()["contact_status"] == "COMPLETE", r.text[:200])
    now = c.get(f"{S}/families/{one['id']}").json()["version"]
    check("le Secrétariat ne renomme pas une famille (403)", c.patch(f"{S}/families/{one['id']}", headers=H_(**{"If-Match": str(now)}), json={"display_name": "Autre"}).status_code == 403)
    check("le Secrétariat ne regroupe pas les familles (403)", c.post(f"{S}/families/merge", headers=H_(), json={"target_family_id": one["id"], "source_family_ids": [str(fam)], "reason": "essai de regroupement"}).status_code == 403)
    check("sans le droit, le contact n'est pas modifiable (403)", as_(whole).patch(f"{S}/families/{one['id']}", headers=H_(**{"If-Match": "1"}), json={"phone": "1"}).status_code == 403)
    check("liste inconnue refusée (422)", as_(whole).get(f"{S}/students?kind=AUTRE").status_code == 422)
    for fmt in ("pdf", "xlsx"):
        check(f"export {fmt} de la liste ouverte", as_(whole).get(f"{S}/exports/students.{fmt}?kind=NEW").status_code == 200
              and as_(whole).get(f"{S}/exports/families.{fmt}?contact_status=TO_COMPLETE").status_code == 200)


def cards_base_to_complete(A) -> int:
    """The two families created by the shared fixture keep the default contact status of the database."""
    return H.one("SELECT count(*) FROM families WHERE school_id=:s AND code LIKE 'F-%' AND contact_status='TO_COMPLETE'", s=A["id"])[0]


if __name__ == "__main__":
    run(school("CARD"))
    H.CLIENT.__exit__(None, None, None)
    bad = [n for s, n in H.RESULTS if s == "FAIL"]
    print(f"\n{len(H.RESULTS) - len(bad)} PASS / {len(bad)} FAIL")
    sys.exit(1 if bad else 0)
