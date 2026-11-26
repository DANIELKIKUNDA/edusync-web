"""A pupil changes class during the year (V2 lot 4f, owner 2026-11-26: « les cotes des cours qui se trouvent dans l'autre
classe les suivent directement »). Called in the same transaction as the change of class (schooling).

Every mark of a course that the new class also teaches moves with him; when the new programme has another maximum for
that period, the mark is converted like a change of the State's model: round(mark ÷ old max × new max), half up. A mark
of a course the new class does not teach stays with the old class (history). Never overwrites a mark already in the new
class. Each move is written in the mark's history (origin CHGT_CLASSE)."""
from __future__ import annotations

from sqlalchemy import text

from edusync.modules.pedagogy.domain import grades as gd
from edusync.modules.pedagogy.domain.model_change import convert

SQL_NEW_LINES = """SELECT l.course_code,""" + ",".join(f"l.{col}" for col in gd.COLUMN_OF.values()) + """
    FROM school_classes c JOIN pedagogy_class_links lk ON lk.class_id=c.id
    JOIN pedagogy_programmes p ON p.school_id=c.school_id AND p.academic_year_id=c.academic_year_id AND p.ref_class_code=lk.ref_class_code AND p.status='VALIDATED'
    JOIN pedagogy_programme_lines l ON l.programme_id=p.id AND l.taught
    WHERE c.id=:c AND c.school_id=:s"""
SQL_MARKS = """SELECT id,course_code,period_code,status,value,max_value FROM pedagogy_grades
    WHERE school_id=:s AND student_id=:st AND class_id=:old FOR UPDATE"""
SQL_TAKEN = """SELECT course_code,period_code FROM pedagogy_grades WHERE school_id=:s AND student_id=:st AND class_id=:new"""
SQL_MOVE = """UPDATE pedagogy_grades SET class_id=:new, value=:v, max_value=:mx, version=version+1 WHERE id=:id"""
SQL_HISTORY = """INSERT INTO pedagogy_grade_history(school_id,grade_id,old_status,old_value,new_status,new_value,changed_by,source)
    VALUES(:s,:g,:st,:ov,:st,:nv,NULL,'CHGT_CLASSE')"""


def follow(conn, school_id, student_id, old_class_id, new_class_id) -> int:
    """Move the pupil's marks to his new class. Returns how many marks moved."""
    params = {"s": str(school_id), "st": str(student_id), "old": str(old_class_id), "new": str(new_class_id)}
    lines = {r["course_code"]: {code: int(r[col]) for code, col in gd.COLUMN_OF.items()}
             for r in conn.execute(text(SQL_NEW_LINES), {"c": str(new_class_id), "s": str(school_id)}).mappings()}
    if not lines:
        return 0
    taken = {(r[0], r[1]) for r in conn.execute(text(SQL_TAKEN), params)}
    moved = 0
    for m in conn.execute(text(SQL_MARKS), params).mappings().all():
        new_max = lines.get(m["course_code"], {}).get(m["period_code"], 0)
        if new_max <= 0 or (m["course_code"], m["period_code"]) in taken:
            continue
        value = m["value"]
        if m["status"] == "NOTE" and value is not None and int(m["max_value"]) != new_max:
            value = convert(int(value), int(m["max_value"]), new_max)
        conn.execute(text(SQL_MOVE), {**params, "v": value, "mx": new_max, "id": str(m["id"])})
        conn.execute(text(SQL_HISTORY), {"s": str(school_id), "g": str(m["id"]), "st": m["status"], "ov": m["value"], "nv": value})
        moved += 1
    return moved
