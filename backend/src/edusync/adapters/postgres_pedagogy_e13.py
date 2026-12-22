"""SQL of e13.py, moved out of the route (architecture of 20/12/2026)."""
from __future__ import annotations

from sqlalchemy import text

from edusync.adapters.postgres_pedagogy_proclamations import SQL_SECTION

SQL_ACTIVE = """SELECT * FROM pedagogy_e13 WHERE school_id=:s AND class_id=:c AND status='APPLIED'"""
SQL_GRADES = """SELECT student_id,course_code,period_code,status,value,max_value FROM pedagogy_grades
    WHERE school_id=:s AND class_id=:c AND academic_year_id=:y AND student_id = ANY(CAST(:ids AS uuid[]))"""
SQL_UPSERT = """INSERT INTO pedagogy_grades(school_id,academic_year_id,class_id,student_id,course_code,period_code,status,value,max_value,entered_by)
    VALUES(:s,:y,:c,:st,:k,:p,:status,:v,:mx,:m)
    ON CONFLICT (class_id,student_id,course_code,period_code) DO UPDATE
      SET status=EXCLUDED.status, value=EXCLUDED.value, max_value=EXCLUDED.max_value, entered_by=EXCLUDED.entered_by, entered_at=now(),
          version=pedagogy_grades.version+1
    RETURNING id"""
SQL_HISTORY = """INSERT INTO pedagogy_grade_history(school_id,grade_id,old_status,old_value,new_status,new_value,changed_by,source)
    VALUES(:s,:g,:os,:ov,:ns,:nv,:m,'E13')"""
SQL_INSERT = """INSERT INTO pedagogy_e13(school_id,academic_year_id,class_id,maximum,items,previous,applied_by,applied_by_name)
    VALUES(:s,:y,:c,:mx,CAST(:items AS jsonb),CAST(:prev AS jsonb),:m,:who) RETURNING id,applied_at"""
SQL_ONE = """SELECT * FROM pedagogy_e13 WHERE school_id=:s AND id=:i"""
SQL_CANCEL = """UPDATE pedagogy_e13 SET status='CANCELLED',cancelled_by=:m,cancelled_at=now() WHERE id=:i AND school_id=:s AND status='APPLIED'"""


class PostgresE13Desk:
    def __init__(self, connection):
        self.connection = connection

    def section_code(self, params):
        return self.connection.execute(text(SQL_SECTION), params).scalar_one_or_none()

    def active_e13(self, params):
        return self.connection.execute(text(SQL_ACTIVE), params).mappings().first()

    def active_e13_exists(self, params):
        return self.connection.execute(text(SQL_ACTIVE), params).first()

    def grade_cells(self, params):
        return self.connection.execute(text(SQL_GRADES), params).mappings()

    def upsert_grade(self, params):
        return self.connection.execute(text(SQL_UPSERT), params).scalar_one()

    def trace_grade(self, params):
        return self.connection.execute(text(SQL_HISTORY), params)

    def record_e13(self, params):
        return self.connection.execute(text(SQL_INSERT), params).mappings().one()

    def e13(self, params):
        return self.connection.execute(text(SQL_ONE), params).mappings().first()

    def cancel_e13(self, params):
        return self.connection.execute(text(SQL_CANCEL), params).rowcount

    def active_e13_row(self, params):
        return self.connection.execute(text(SQL_ACTIVE), params).mappings().first()
