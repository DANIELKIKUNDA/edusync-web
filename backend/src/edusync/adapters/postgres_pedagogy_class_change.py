"""SQL of class_change.py, moved out of the route (architecture of 20/12/2026)."""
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


class PostgresClassChangeDesk:
    def __init__(self, connection):
        self.connection = connection

    def new_lines(self, params):
        return self.connection.execute(text(SQL_NEW_LINES), params).mappings()

    def taken_cells(self, params):
        return self.connection.execute(text(SQL_TAKEN), params)

    def marks(self, params):
        return self.connection.execute(text(SQL_MARKS), params).mappings().all()

    def move_mark(self, params):
        return self.connection.execute(text(SQL_MOVE), params)

    def trace_mark(self, params):
        return self.connection.execute(text(SQL_HISTORY), params)
