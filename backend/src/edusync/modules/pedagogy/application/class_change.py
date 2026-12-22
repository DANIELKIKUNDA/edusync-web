"""A pupil changes class during the year (V2 lot 4f, owner 2026-11-26: « les cotes des cours qui se trouvent dans l'autre
classe les suivent directement »). Called in the same transaction as the change of class (schooling).

Every mark of a course that the new class also teaches moves with him; when the new programme has another maximum for
that period, the mark is converted like a change of the State's model: round(mark ÷ old max × new max), half up. A mark
of a course the new class does not teach stays with the old class (history). Never overwrites a mark already in the new
class. Each move is written in the mark's history (origin CHGT_CLASSE)."""
from __future__ import annotations


from edusync.adapters.postgres_pedagogy_class_change import PostgresClassChangeDesk
from edusync.modules.pedagogy.domain import grades as gd
from edusync.modules.pedagogy.domain.model_change import convert


def follow(conn, school_id, student_id, old_class_id, new_class_id) -> int:
    """Move the pupil's marks to his new class. Returns how many marks moved."""
    params = {"s": str(school_id), "st": str(student_id), "old": str(old_class_id), "new": str(new_class_id)}
    lines = {r["course_code"]: {code: int(r[col]) for code, col in gd.COLUMN_OF.items()}
             for r in PostgresClassChangeDesk(conn).new_lines({"c": str(new_class_id), "s": str(school_id)})}
    if not lines:
        return 0
    taken = {(r[0], r[1]) for r in PostgresClassChangeDesk(conn).taken_cells(params)}
    moved = 0
    for m in PostgresClassChangeDesk(conn).marks(params):
        new_max = lines.get(m["course_code"], {}).get(m["period_code"], 0)
        if new_max <= 0 or (m["course_code"], m["period_code"]) in taken:
            continue
        value = m["value"]
        if m["status"] == "NOTE" and value is not None and int(m["max_value"]) != new_max:
            value = convert(int(value), int(m["max_value"]), new_max)
        PostgresClassChangeDesk(conn).move_mark({**params, "v": value, "mx": new_max, "id": str(m["id"])})
        PostgresClassChangeDesk(conn).trace_mark({"s": str(school_id), "g": str(m["id"]), "st": m["status"], "ov": m["value"], "nv": value})
        moved += 1
    return moved
