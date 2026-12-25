"""Présences, étape 2 : la conduite suit l'appel — real HTTP + real PostgreSQL (owner, 2026-12-24).

    python tools/local/isolated_db.py env <db> -- ../.venv/Scripts/python.exe ../tools/ci/attendance_conduct_postgres_integration.py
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

BASE, CONDUCT = "/api/v1/pedagogy/attendance", "/api/v1/pedagogy/conduct"
TODAY = datetime.now(ZoneInfo("Africa/Lubumbashi")).date()


def back(n: int) -> date:
    d = TODAY
    while n:
        d -= timedelta(days=1)
        n -= d.weekday() != 6
    return d


def run(A: dict) -> None:
    print("\n== La conduite suit l’appel (25/12/2026)")
    sec = A["classes"]["SECONDAIRE"]
    sql("UPDATE academic_years SET start_date=:a,end_date=:b WHERE id=:y", a=TODAY - timedelta(days=120), b=TODAY + timedelta(days=120), y=A["year"])
    sql("INSERT INTO saas_entitlements(school_id,module_code,source,status,reason) VALUES(:s,'ACADEMIC','MANUAL','ACTIVE','essai') ON CONFLICT DO NOTHING", s=A["id"])
    sql("INSERT INTO pedagogy_class_links(class_id,school_id,ref_class_code) SELECT :c,:s,code FROM ref_classes WHERE structure='SEMESTRIEL' ORDER BY code LIMIT 1", c=sec, s=A["id"])
    cal = uuid.uuid4()
    sql("INSERT INTO pedagogy_calendars(id,school_id,academic_year_id,structure,status,validated_at) VALUES(:i,:s,:y,'SEMESTRIEL','VALIDATED',now())", i=cal, s=A["id"], y=A["year"])
    for n, (code, a, b) in enumerate((("P1", -60, 10), ("P2", 11, 40), ("EX1", 41, 50), ("P3", 51, 80), ("P4", 81, 100), ("EX2", 101, 119)), 1):
        sql("INSERT INTO pedagogy_calendar_periods(calendar_id,school_id,code,sort_order,starts_on,ends_on) VALUES(:c,:s,:k,:n,:a,:b)",
            c=cal, s=A["id"], k=code, n=n, a=TODAY + timedelta(days=a), b=TODAY + timedelta(days=b))
    head = actor_for("DIRECTEUR_ETUDES", A["id"])
    teacher = actor_for("ENSEIGNANT", A["id"])
    sql("INSERT INTO pedagogy_class_titulars(class_id,school_id,membership_id) VALUES(:c,:s,:m)", c=sec, s=A["id"], m=teacher.membership_id)
    P = [str(D.pupil(A, "SECONDAIRE", n)[0]) for n in ("ABSENT", "RETARD", "RENVOYE", "SIGNALE", "RECENT")]
    sql("UPDATE enrollments SET enrolled_on=:d,status='VALIDATED' WHERE class_id=:c", d=TODAY - timedelta(days=120), c=sec)
    shown = [x["student_id"] for x in as_(head).put(BASE + "/settings", json={"saturday": True, "twice": []}) and as_(head).get(f"{BASE}/class/{sec}").json()["pupils"]]
    old, recent = back(6), back(2)

    def call(day, absent=(), late=()):
        r = as_(head).post(BASE + "/calls", headers=key(), json={"class_id": str(sec), "day": day.isoformat(), "moment": "ENTRY", "pupils": shown, "absent": list(absent), "late": list(late)})
        assert r.status_code == 201, r.text

    def conduct() -> dict:
        r = as_(head).get(f"{CONDUCT}/class/{sec}?period=P1")
        assert r.status_code == 200, r.text
        return {p["student_id"]: p for p in r.json()["pupils"]}

    def excuse(pupil, reason="SICK"):
        return as_(teacher).post(BASE + "/excuses", headers=key(), json={"class_id": str(sec), "student_id": pupil, "starts_on": old.isoformat(), "ends_on": old.isoformat(), "reason": reason, "note": ""})

    absent, late, sent_home, reported, new = P
    call(old, absent=[absent, sent_home, reported], late=[late])
    call(recent, absent=[new])
    excuse(sent_home, "FEES")
    sql("""INSERT INTO pedagogy_conduct_facts(school_id,academic_year_id,class_id,student_id,period_code,rule_code,rule_label,points,occurred_on)
           VALUES(:s,:y,:c,:p,'P1','ABSENCE','Absence non justifiée',-5,:d)""", s=A["id"], y=A["year"], c=sec, p=reported, d=old)
    c = conduct()
    check("absent sans justification depuis plus de 3 jours d’école : −5", c[absent]["points"] == 95 and c[absent]["recent"][0]["from_call"] and not c[absent]["recent"][0]["can_cancel"], c[absent])
    check("retard : −2 tout de suite", c[late]["points"] == 98 and c[late]["lates"] == 1, c[late])
    check("renvoyé pour les frais : aucun point perdu", c[sent_home]["points"] == 100, c[sent_home])
    check("déjà signalé à la main : compté une seule fois", c[reported]["points"] == 95, c[reported])
    check("absence récente : la famille a encore le temps", c[new]["points"] == 100, c[new])
    kept = excuse(absent)
    check("justifiée plus tard : les points reviennent", kept.status_code == 201 and conduct()[absent]["points"] == 100, kept.text[:200])
    as_(teacher).post(f"{BASE}/excuses/{kept.json()['id']}/withdraw", json={"class_id": str(sec), "student_id": absent})
    check("justification retirée : l’absence compte de nouveau", conduct()[absent]["points"] == 95)

    door = "/api/v1/pedagogy/calendars/SEMESTRIEL/periods/P1"
    shut = as_(head).post(door + "/close"), as_(head).post(door + "/close")
    kept_facts = lambda: one("SELECT count(*) FROM pedagogy_conduct_facts WHERE school_id=:s AND origin='ATTENDANCE' AND cancelled_at IS NULL", s=A["id"])[0]      # noqa: E731
    check("clôture (touchée deux fois) : les faits de l’appel sont écrits une seule fois", [r.status_code for r in shut] == [200, 200] and kept_facts() == 2, (shut[0].text[:300], kept_facts()))
    excuse(absent)
    c = conduct()
    check("période clôturée : la conduite ne bouge plus", (c[absent]["points"], c[late]["points"], c[reported]["points"]) == (95, 98, 95), (c[absent], c[late]))
    r = as_(head).post(door + "/reopen", json={"reason": "Justification reçue en retard"})
    c = conduct()
    check("période rouverte : la conduite suit de nouveau l’appel", r.status_code == 200 and kept_facts() == 0 and (c[absent]["points"], c[late]["points"]) == (100, 98), (r.text[:200], c[absent]))
    as_(head).post(door + "/close")
    check("reclôturée : seulement le retard reste", kept_facts() == 1 and conduct()[late]["points"] == 98, kept_facts())
    as_(head).post(door + "/reopen", json={"reason": "Essai du barème"})
    for code, points in (("RETARD", -4), ("TENUE", -2)):
        sql("INSERT INTO pedagogy_conduct_rules(school_id,code,label,points) VALUES(:s,:c,:c,:p)", s=A["id"], c=code, p=points)
    sql("UPDATE attendance_excuses SET removed_at=now() WHERE student_id=:p", p=absent)
    c = conduct()
    check("le barème de l’école décide : retard à −4, absence retirée du barème = rien", (c[late]["points"], c[absent]["points"]) == (96, 100), (c[late], c[absent]))


def main() -> int:
    run(school("A"))
    H.CLIENT.__exit__(None, None, None)
    fails = [r for r in H.RESULTS if r[0] == "FAIL"]
    print(f"\n{len(H.RESULTS) - len(fails)}/{len(H.RESULTS)} PASS · {len(fails)} FAIL")
    return 1 if fails else 0


if __name__ == "__main__":
    raise SystemExit(main())
