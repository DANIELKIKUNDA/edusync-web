"""The marks of a pupil in the old and the new class; each move is written in the mark's history (origin CHGT_CLASSE)."""
from __future__ import annotations

from sqlalchemy import text

from edusync.modules.pedagogy.domain import grades as gd

SQL_NEW_LINES = """SELECT l.course_code,""" + ",".join(f"l.{col}" for col in gd.COLUMN_OF.values()) + """
    FROM school_classes c JOIN pedagogy_class_links lk ON lk.class_id=c.id
    JOIN pedagogy_programmes p ON p.school_id=c.school_id AND p.academic_year_id=c.academic_year_id AND p.ref_class_code=lk.ref_class_code AND p.status='VALIDATED'
    JOIN pedagogy_programme_lines l ON l.programme_id=p.id AND l.taught
    WHERE c.id=:c AND c.school_id=:s"""
SQL_TAKEN = """SELECT course_code,period_code FROM pedagogy_grades WHERE school_id=:s AND student_id=:st AND class_id=:new"""
SQL_MARKS = """SELECT id,course_code,period_code,status,value,max_value FROM pedagogy_grades
    WHERE school_id=:s AND student_id=:st AND class_id=:old FOR UPDATE"""
SQL_MOVE = """UPDATE pedagogy_grades SET class_id=:new, value=:v, max_value=:mx, version=version+1 WHERE id=:id"""
SQL_HISTORY = """INSERT INTO pedagogy_grade_history(school_id,grade_id,old_status,old_value,new_status,new_value,changed_by,source)
    VALUES(:s,:g,:st,:ov,:st,:nv,NULL,'CHGT_CLASSE')"""


class PostgresPupilMarks:
    def __init__(self, connection, school_id, student_id):
        self.connection, self.p = connection, {"s": str(school_id), "st": str(student_id)}

    def maxima(self, class_id):
        return {r["course_code"]: {code: int(r[col]) for code, col in gd.COLUMN_OF.items()}
                for r in self.connection.execute(text(SQL_NEW_LINES), {"c": str(class_id), "s": self.p["s"]}).mappings()}

    def taken(self, class_id):
        return {(r[0], r[1]) for r in self.connection.execute(text(SQL_TAKEN), {**self.p, "new": str(class_id)})}

    def in_class(self, class_id):
        return self.connection.execute(text(SQL_MARKS), {**self.p, "old": str(class_id)}).mappings().all()

    def move(self, moved, to_class_id):
        m = moved.mark
        self.connection.execute(text(SQL_MOVE), {"new": str(to_class_id), "v": moved.value, "mx": moved.maximum, "id": str(m["id"])})
        self.connection.execute(text(SQL_HISTORY), {"s": self.p["s"], "g": str(m["id"]), "st": m["status"], "ov": m["value"], "nv": moved.value})
