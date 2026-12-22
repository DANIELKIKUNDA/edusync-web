"""SQL of deliberations.py, moved out of the route (architecture of 20/12/2026)."""
from __future__ import annotations

from sqlalchemy import text

from edusync.adapters.charge_balance import still_owed
from edusync.adapters.postgres_pedagogy_proclamations import SQL_SECTION

SQL_CRITERIA = """SELECT scope,scope_key,deliberate_from,success,light_margin,max_light,financial_courses,updated_at FROM pedagogy_deliberation_criteria
    WHERE school_id=:s AND academic_year_id=:y AND ((scope='SCHOOL' AND scope_key='') OR (scope='LEVEL' AND scope_key=:lvl)
      OR (scope='CLASS' AND scope_key=:c))"""
SQL_DEBTORS = ("""SELECT DISTINCT e.student_id FROM finance_charges fc JOIN enrollments e ON e.id=fc.enrollment_id
    WHERE e.school_id=:s AND e.class_id=:c AND e.academic_year_id=:y AND fc.school_id=e.school_id AND fc.status='ACTIVE' AND coalesce(fc.due_date, CURRENT_DATE)<=CURRENT_DATE AND """
               + still_owed("fc") + " > 0")
SQL_SAVE_CRITERIA = """INSERT INTO pedagogy_deliberation_criteria(school_id,academic_year_id,scope,scope_key,deliberate_from,success,light_margin,max_light,
      financial_courses,updated_by)
    VALUES(:s,:y,:scope,:key,:f,:sc,:lm,:ml,:fc,:m)
    ON CONFLICT (school_id,academic_year_id,scope,scope_key) DO UPDATE SET deliberate_from=EXCLUDED.deliberate_from, success=EXCLUDED.success,
      light_margin=EXCLUDED.light_margin, max_light=EXCLUDED.max_light, financial_courses=EXCLUDED.financial_courses,
      updated_by=EXCLUDED.updated_by, updated_at=now()"""
SQL_ACTIVE = """SELECT * FROM pedagogy_deliberations WHERE school_id=:s AND class_id=:c AND status='APPLIED' ORDER BY round"""
SQL_CELLS = """SELECT student_id,course_code,period_code,status,value,max_value FROM pedagogy_grades
    WHERE school_id=:s AND class_id=:c AND academic_year_id=:y"""
SQL_UPSERT = """INSERT INTO pedagogy_grades(school_id,academic_year_id,class_id,student_id,course_code,period_code,status,value,max_value,entered_by)
    VALUES(:s,:y,:c,:st,:k,:p,:status,:v,:mx,:m)
    ON CONFLICT (class_id,student_id,course_code,period_code) DO UPDATE
      SET status=EXCLUDED.status, value=EXCLUDED.value, max_value=EXCLUDED.max_value, entered_by=EXCLUDED.entered_by, entered_at=now(),
          version=pedagogy_grades.version+1
    RETURNING id"""
SQL_HISTORY = """INSERT INTO pedagogy_grade_history(school_id,grade_id,old_status,old_value,new_status,new_value,changed_by,source)
    VALUES(:s,:g,:os,:ov,:ns,:nv,:m,'DELIBERATION')"""
SQL_INSERT = """INSERT INTO pedagogy_deliberations(school_id,academic_year_id,class_id,round,criteria,proposals,previous,applied_by,applied_by_name)
    VALUES(:s,:y,:c,:r,CAST(:crit AS jsonb),CAST(:props AS jsonb),CAST(:prev AS jsonb),:m,:who) RETURNING id,applied_at"""
SQL_ONE = """SELECT * FROM pedagogy_deliberations WHERE school_id=:s AND id=:i"""
SQL_CANCEL = """UPDATE pedagogy_deliberations SET status='CANCELLED',cancelled_by=:m,cancelled_at=now() WHERE id=:i AND school_id=:s AND status='APPLIED'"""
SQL_MY_COURSES = """SELECT course_code FROM pedagogy_teaching_assignments WHERE school_id=:s AND class_id=:c AND membership_id=:m"""
SQL_REP_MARKS = """SELECT student_id,course_code,percent,entered_at FROM pedagogy_repechage_marks WHERE school_id=:s AND class_id=:c AND academic_year_id=:y"""
SQL_REP_SAVE = """INSERT INTO pedagogy_repechage_marks(school_id,academic_year_id,class_id,student_id,course_code,percent,entered_by)
    VALUES(:s,:y,:c,:st,:k,:pc,:m)
    ON CONFLICT (class_id,student_id,course_code) DO UPDATE SET percent=EXCLUDED.percent, entered_by=EXCLUDED.entered_by,
      entered_at=now(), version=pedagogy_repechage_marks.version+1"""
SQL_MY_REPECHAGES = """SELECT d.class_id, c.label AS class_label, d.proposals, a.course_code
    FROM pedagogy_deliberations d JOIN school_classes c ON c.id=d.class_id
    JOIN pedagogy_teaching_assignments a ON a.class_id=d.class_id AND a.membership_id=:m
    WHERE d.school_id=:s AND d.academic_year_id=:y AND d.round=1 AND d.status='APPLIED'
      AND NOT EXISTS (SELECT 1 FROM pedagogy_deliberations d2 WHERE d2.class_id=d.class_id AND d2.round=2 AND d2.status='APPLIED')"""


class PostgresDeliberationsDesk:
    def __init__(self, connection):
        self.connection = connection

    def criteria(self, params):
        return self.connection.execute(text(SQL_CRITERIA), params).mappings()

    def debtors(self, params):
        return self.connection.execute(text(SQL_DEBTORS), params)

    def section_code(self, params):
        return self.connection.execute(text(SQL_SECTION), params).scalar_one_or_none()

    def save_criteria(self, params):
        return self.connection.execute(text(SQL_SAVE_CRITERIA), params)

    def applied_rounds(self, params):
        return self.connection.execute(text(SQL_ACTIVE), params).mappings()

    def grade_cells(self, params):
        return self.connection.execute(text(SQL_CELLS), params).mappings()

    def upsert_grade(self, params):
        return self.connection.execute(text(SQL_UPSERT), params).scalar_one()

    def trace_grade(self, params):
        return self.connection.execute(text(SQL_HISTORY), params)

    def record_deliberation(self, params):
        return self.connection.execute(text(SQL_INSERT), params).mappings().one()

    def deliberation(self, params):
        return self.connection.execute(text(SQL_ONE), params).mappings().first()

    def cancel_deliberation(self, params):
        return self.connection.execute(text(SQL_CANCEL), params).rowcount

    def my_courses(self, params):
        return self.connection.execute(text(SQL_MY_COURSES), params)

    def repechage_marks(self, params):
        return self.connection.execute(text(SQL_REP_MARKS), params).mappings()

    def save_repechage_mark(self, params):
        return self.connection.execute(text(SQL_REP_SAVE), params)

    def my_repechages(self, params):
        return self.connection.execute(text(SQL_MY_REPECHAGES), params).mappings()

    def record_deliberation_plain(self, params):
        return self.connection.execute(text(SQL_INSERT), params)
