"""The assistant that warns by itself (V2 lot 4g, owner 2026-11-26: « mon système doit être comme un agent IA »; « il ne faut
pas donner le travail au chef »). Called by the periodic evaluation (alerts.supervision), only for schools with the module.

It looks at every class of the active year, with the rules of domain.results and domain.missing, and tells the right
person the one thing to do — in the bell (and on the phone for the direction):
* the titular — « Votre classe est prête : proclamez … »; the marks of a pupil who arrived late, that he may give;
* each teacher — the catch-up marks still missing in his courses for the periods already over;
* the direction of the section — the classes whose period is over for 3 days or more and still not proclaimed.
The same message is never sent twice within 2 days. Nothing is decided for anybody: it only tells."""
from __future__ import annotations

import logging
from datetime import date, timedelta
from types import SimpleNamespace

from sqlalchemy import text

from edusync.modules.pedagogy.domain import missing as ms
from edusync.modules.pedagogy.domain import results as rs
from edusync.shared.infrastructure.realtime import note_inbox_changed

log = logging.getLogger(__name__)
DIRECTION = "pedagogy.calendar.manage"
LATE_FOR_DIRECTION = 3                 # days after the end of a period before the direction is told « pas encore proclamée »
SQL_CLASSES = """SELECT c.id,c.label,s.code AS section_code,s.label AS section_label,rc.structure,
      (SELECT m.user_id FROM pedagogy_class_titulars t JOIN school_memberships m ON m.id=t.membership_id AND m.active WHERE t.class_id=c.id) AS titular_user
    FROM school_classes c JOIN school_sections s ON s.id=c.section_id
    JOIN pedagogy_class_links lk ON lk.class_id=c.id JOIN ref_classes rc ON rc.code=lk.ref_class_code
    WHERE c.school_id=:s AND c.academic_year_id=:y AND c.enabled
      AND EXISTS (SELECT 1 FROM pedagogy_programmes p WHERE p.school_id=c.school_id AND p.academic_year_id=c.academic_year_id
                  AND p.ref_class_code=lk.ref_class_code AND p.status='VALIDATED')
    ORDER BY s.code, c.label"""
SQL_TEACHERS = """SELECT a.class_id,a.course_code,m.user_id FROM pedagogy_teaching_assignments a
    JOIN school_memberships m ON m.id=a.membership_id AND m.active WHERE a.school_id=:s"""
SQL_PROCLAIMED = """SELECT class_id,column_code FROM pedagogy_proclamations WHERE school_id=:s AND academic_year_id=:y AND status='PROCLAIMED'"""
SQL_ARRIVALS = """SELECT student_id,enrolled_on FROM enrollments WHERE school_id=:s AND class_id=:c AND academic_year_id=:y
    AND status IN ('VALIDATED','COMPLETED')"""
SQL_CATCH_UP = """SELECT DISTINCT g.student_id,g.course_code,g.period_code FROM pedagogy_grades g
    JOIN pedagogy_grade_history h ON h.grade_id=g.id AND h.source='RATTRAPAGE' WHERE g.school_id=:s AND g.class_id=:c"""
SQL_SENT = """SELECT 1 FROM notifications WHERE school_id=:s AND user_id=:u AND category='PEDAGOGIE' AND title=:t AND body=:b
    AND created_at > now() - interval '2 days' LIMIT 1"""
SQL_NOTIFY = """INSERT INTO notifications(school_id,user_id,category,severity,title,body,link_path)
    VALUES(:s,:u,'PEDAGOGIE','INFO',:t,:b,'/pedagogie')"""


def _tell(conn, school_id, user_id, title: str, lines: list[str]) -> int:
    if not user_id or not lines:
        return 0
    body = "\n".join(lines[:12]) + (f"\n… et {len(lines) - 12} autre(s)" if len(lines) > 12 else "")
    params = {"s": str(school_id), "u": str(user_id), "t": title[:180], "b": body[:2000]}
    if conn.execute(text(SQL_SENT), params).first():
        return 0
    conn.execute(text(SQL_NOTIFY), params)
    note_inbox_changed(str(user_id), school_id)
    return 1


def _label(code: str) -> str:
    return "l’année" if code == "TG" else rs.LABELS[code]


def run(conn, school_id, today: date | None = None) -> int:
    """One pass of the assistant for one school. Returns the number of notifications written."""
    from edusync.modules.alerts.application.school_alerts import capability_alert
    from edusync.modules.pedagogy.api.calendar import period_states
    from edusync.modules.pedagogy.api.results import load_class
    today = today or date.today()
    year = conn.execute(text("SELECT id,label FROM academic_years WHERE school_id=:s AND status='ACTIVE'"), {"s": str(school_id)}).mappings().first()
    if year is None:
        return 0
    year = dict(year)
    who = SimpleNamespace(school_id=school_id)
    states = {s: period_states(conn, who, year, s) for s in ("TRIMESTRIEL", "SEMESTRIEL")}
    teachers: dict[tuple[str, str], str] = {(str(r[0]), r[1]): str(r[2]) for r in conn.execute(text(SQL_TEACHERS), {"s": str(school_id)})}
    proclaimed = {(str(r[0]), r[1]) for r in conn.execute(text(SQL_PROCLAIMED), {"s": str(school_id), "y": str(year["id"])})}
    to_titular: dict[str, list[str]] = {}
    to_teacher: dict[str, list[str]] = {}
    late_titular: dict[str, list[str]] = {}
    late_sections: dict[tuple[str, str], list[str]] = {}
    for c in conn.execute(text(SQL_CLASSES), {"s": str(school_id), "y": str(year["id"])}).mappings().all():
        structure = c["structure"] or "SEMESTRIEL"
        st = states.get(structure) or {}
        if not st:
            continue
        data = load_class(conn, school_id, year, c["id"])
        if not data["lines"]:
            continue
        done = [p for p in ("P1", "P2", "EX1", "P3", "P4", "EX2", "P5", "P6", "EX3") if st.get(p, {}).get("state") in ("OPEN", "CLOSED")]
        # 1. the first column over and not proclaimed: ready → the titular; late → the direction of the section
        for code, src in rs.STRUCTURES[structure]:
            if not all(p in done for p in src) or (str(c["id"]), code) in proclaimed:
                continue
            results = rs.class_results(data["lines"], structure, code, data["pupils"], data["marks"])
            ranked = sum(1 for r in results if r.status == "CLASSE")
            nc = sum(1 for r in results if r.status == "NON_CLASSE")
            if ranked and not nc and c["titular_user"]:
                to_titular.setdefault(str(c["titular_user"]), []).append(f"{c['label']} : proclamez les résultats de {_label(code)}.")
            ends = max(st[p]["ends_on"] for p in src)
            if ranked + nc and ends + timedelta(days=LATE_FOR_DIRECTION) <= today:
                late_sections.setdefault((c["section_code"], c["section_label"]), []).append(
                    f"{c['label']} — {_label(code)}" + (f" ({nc} non classé{'s' if nc > 1 else ''})" if nc else ""))
            break
        # 2. the marks still missing for the periods over: to the course teacher; a late pupil's: to the titular
        if not done:
            continue
        params = {"s": str(school_id), "c": str(c["id"]), "y": str(year["id"])}
        arrivals = {str(r[0]): r[1] for r in conn.execute(text(SQL_ARRIVALS), params)}
        caught = {(str(r[0]), r[1], r[2]) for r in conn.execute(text(SQL_CATCH_UP), params)}
        ends = {p: s["ends_on"] for p, s in st.items() if s.get("ends_on")}
        per_course: dict[str, dict[str, int]] = {}
        for e in ms.analyse(data["lines"], structure, data["pupils"], data["marks"], data["absent"], done, arrivals, ends, caught):
            late = [g for course in e["courses"] for g in course["gaps"] if g["reason"] == "ARRIVE_APRES"]
            if late and c["titular_user"]:
                late_titular.setdefault(str(c["titular_user"]), []).append(
                    f"{e['name']} ({c['label']}) : {len(late)} cote{'s' if len(late) > 1 else ''} de rattrapage, vous pouvez les donner.")
            for course in e["courses"]:
                for g in course["gaps"]:
                    if g["reason"] != "ARRIVE_APRES":
                        per_course.setdefault(course["course_code"], {}).setdefault(g["period"], 0)
                        per_course[course["course_code"]][g["period"]] += 1
        labels = {line.course_code: line.label for line in data["lines"]}
        for course, periods in per_course.items():
            user = teachers.get((str(c["id"]), course))
            if user:
                for period, n in periods.items():
                    to_teacher.setdefault(user, []).append(f"{labels[course]} — {c['label']} ({rs.LABELS[period]}) : {n} élève{'s' if n > 1 else ''} sans cote")
    sent = 0
    for user, lines in to_titular.items():
        sent += _tell(conn, school_id, user, "Votre classe est prête à être proclamée", lines)
    for user, lines in late_titular.items():
        sent += _tell(conn, school_id, user, "Élèves arrivés en retard : cotes à donner", lines)
    for user, lines in to_teacher.items():
        sent += _tell(conn, school_id, user, "Cotes de rattrapage à donner", lines)
    for (code, label), lines in late_sections.items():
        sent += capability_alert(conn, school_id=school_id, required_capability=DIRECTION, scope_type="SECTION", scope_value=code,
                                 title=f"{label} : résultats pas encore proclamés", body="\n".join(lines[:15]),
                                 dedupe_key=f"procl:{school_id}:{code}:{today.isoformat()}", link_path="/pedagogie")
    return sent
