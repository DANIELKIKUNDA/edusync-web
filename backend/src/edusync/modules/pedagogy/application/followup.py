"""Follow-up of grade entry (V2 lot 3c, owner 2026-11-22: « encore plus de facilité »).

* missing(): for each teacher, the (class, course) of a period where present pupils still have no mark;
* remind(): one notification per teacher (bell rings), never twice the same day for the same text;
* automatic reminders: 3 days before a period's entry would normally stop (its end), the teachers who have not finished
  are reminded — called by the existing periodic evaluation (alerts.supervision), only for schools with the module.
"""
from __future__ import annotations

from datetime import date, timedelta


from edusync.adapters.postgres_pedagogy_followup import PostgresFollowupDesk
from edusync.shared.infrastructure.realtime import note_inbox_changed

COLUMN = {"P1": "max_p1", "P2": "max_p2", "EX1": "max_ex1", "P3": "max_p3", "P4": "max_p4", "EX2": "max_ex2", "P5": "max_p5", "P6": "max_p6", "EX3": "max_ex3"}
REMIND_DAYS_BEFORE_END = 3


def missing(conn, school_id, year_id, structure: str, period: str) -> list[dict]:
    """Courses of the period with at least one present pupil without mark, grouped by teacher."""
    col = COLUMN[period]
    teachers: dict[str, dict] = {}
    for r in PostgresFollowupDesk(conn).missing_cells({"s": str(school_id), "y": str(year_id), "p": period, "t": structure}):
        if int(r[col]) <= 0 or (period.startswith("EX") and not r["has_exam"]) or r["pupils"] == 0 or r["graded"] >= r["pupils"]:
            continue
        t = teachers.setdefault(str(r["membership_id"]), {"membership_id": str(r["membership_id"]), "user_id": str(r["user_id"]), "items": []})
        t["items"].append({"class_id": str(r["class_id"]), "class_label": r["class_label"], "course_code": r["course_code"],
                           "course_label": r["course_label"], "period": period, "missing": int(r["pupils"]) - int(r["graded"])})
    return list(teachers.values())


def remind(conn, school_id, teachers: list[dict], *, deadline: date | None = None) -> int:
    """One notification per teacher; the same text is never sent twice the same day."""
    sent = 0
    for t in teachers:
        lines = [f"{i['course_label']} — {i['class_label']} ({i['period']}) : {i['missing']} élève{'s' if i['missing'] > 1 else ''} sans cote" for i in t["items"][:12]]
        if len(t["items"]) > 12:
            lines.append(f"… et {len(t['items']) - 12} autre(s) cours")
        title = f"Cotes à compléter{f' avant le {deadline:%d/%m}' if deadline else ''}"
        body = "\n".join(lines)
        if PostgresFollowupDesk(conn).already_sent({"s": str(school_id), "u": t["user_id"], "t": title, "b": body}):
            continue
        PostgresFollowupDesk(conn).notify({"s": str(school_id), "u": t["user_id"], "t": title[:180], "b": body[:2000]})
        note_inbox_changed(t["user_id"], school_id)
        sent += 1
    return sent


def automatic_reminders(conn, school_id, today: date | None = None) -> int:
    """Periodic pass (alerts.supervision): for every validated calendar, a period whose end is within 3 days and whose
    entry is still open → remind the teachers who have not finished. Silent when nothing is due."""
    today = today or date.today()
    year = PostgresFollowupDesk(conn).active_year_id({"s": str(school_id)})
    if year is None:
        return 0
    rows = PostgresFollowupDesk(conn).period_ends({"s": str(school_id), "y": str(year), "d": today, "d2": today + timedelta(days=REMIND_DAYS_BEFORE_END)})
    sent = 0
    for r in rows:
        sent += remind(conn, school_id, missing(conn, school_id, year, r["structure"], r["code"]), deadline=r["ends_on"])
    return sent
