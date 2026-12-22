"""SQL of router.py, moved out of the route (architecture of 20/12/2026)."""
from __future__ import annotations

from sqlalchemy import text



class PostgresMigrationImportDesk:
    def __init__(self, connection):
        self.connection = connection

    def select_schools(self, params):
        return self.connection.execute(text('SELECT name FROM schools WHERE id=:sid'), params).scalar()

    def select_school_classes(self, params):
        return self.connection.execute(text("SELECT id,code,label FROM school_classes WHERE school_id=:sid AND academic_year_id=:y AND enabled AND (lower(code)=:q OR lower(label)=:q OR lower(coalesce(reference_code,''))=:q) ORDER BY CASE WHEN lower(code)=:q THEN 0 ELSE 1 END LIMIT 2"), params).all()

    def select_students(self, params):
        return self.connection.execute(text("SELECT matricule FROM students WHERE school_id=:sid AND lower(last_name)=:a AND lower(middle_name)=:b AND lower(first_name)=:c LIMIT 1"), params).first()

    def select_academic_years(self, params):
        return self.connection.execute(text('SELECT id,COALESCE(enrollment_start,start_date),COALESCE(enrollment_end,end_date) FROM academic_years WHERE school_id=:sid AND id=:y'), params).first()

    def insert_student_import_batches(self, params):
        return self.connection.execute(text("INSERT INTO student_import_batches(id,school_id,academic_year_id,filename,source_format,created_by) VALUES(:id,:sid,:y,:f,:fmt,:u)"), params)

    def insert_student_import_rows(self, params):
        return self.connection.execute(text("INSERT INTO student_import_rows(school_id,batch_id,row_number,payload,normalized_payload,status,issues) VALUES(:sid,:b,:rn,CAST(:p AS jsonb),CAST(:n AS jsonb),:s,CAST(:i AS jsonb))"), params)

    def update_student_import_batches(self, params):
        return self.connection.execute(text("UPDATE student_import_batches SET total_rows=:t,valid_rows=:v,warning_rows=:w,error_rows=:e,status=CASE WHEN :e=0 THEN 'READY' ELSE 'ANALYZED' END WHERE id=:b"), params)

    def select_student_import_batches(self, params):
        return self.connection.execute(text('SELECT id,academic_year_id,filename,source_format,status,total_rows,valid_rows,warning_rows,error_rows,created_at,executed_at FROM student_import_batches WHERE school_id=:sid ORDER BY created_at DESC LIMIT :lim'), params).mappings().all()

    def select_student_import_batches_2(self, params):
        return self.connection.execute(text('SELECT * FROM student_import_batches WHERE school_id=:sid AND id=:b FOR UPDATE'), params).mappings().first()

    def select_student_import_rows(self, params):
        return self.connection.execute(text("SELECT * FROM student_import_rows WHERE school_id=:sid AND batch_id=:b AND status IN ('VALID','WARNING') ORDER BY row_number FOR UPDATE"), params).mappings().all()

    def select_students_2(self, params):
        return self.connection.execute(text("SELECT 1 FROM students WHERE school_id=:sid AND lower(last_name)=:a AND lower(middle_name)=:b AND lower(first_name)=:c LIMIT 1"), params).first()

    def update_student_import_rows(self, params):
        return self.connection.execute(text("UPDATE student_import_rows SET status='IMPORTED',imported_student_id=:s,imported_enrollment_id=:e WHERE id=:id"), params)

    def update_student_import_batches_2(self, params):
        return self.connection.execute(text("UPDATE student_import_batches SET status='EXECUTED',executed_at=now(),version=version+1 WHERE id=:b"), params)

    def select_staff_members(self, params):
        return self.connection.execute(text('SELECT id,last_name,first_name FROM staff_members WHERE school_id=:sid AND upper(employee_no)=:no LIMIT 1'), params).first()

    def select_staff_members_2(self, params):
        return self.connection.execute(text("SELECT employee_no FROM staff_members WHERE school_id=:sid AND lower(last_name)=:a AND lower(coalesce(first_name,''))=:b AND lower(coalesce(middle_name,''))=:c LIMIT 1"), params).first()

    def insert_staff_import_batches(self, params):
        return self.connection.execute(text("INSERT INTO staff_import_batches(id,school_id,filename,source_format,created_by) VALUES(:id,:sid,:f,:fmt,:u)"), params)

    def insert_staff_import_rows(self, params):
        return self.connection.execute(text("INSERT INTO staff_import_rows(school_id,batch_id,row_number,payload,normalized_payload,status,issues) VALUES(:sid,:b,:rn,CAST(:p AS jsonb),CAST(:n AS jsonb),:s,CAST(:i AS jsonb))"), params)

    def update_staff_import_batches(self, params):
        return self.connection.execute(text("UPDATE staff_import_batches SET total_rows=:t,valid_rows=:v,warning_rows=:w,error_rows=:e,status=CASE WHEN :e=0 THEN 'READY' ELSE 'ANALYZED' END WHERE id=:b"), params)

    def select_staff_import_batches(self, params):
        return self.connection.execute(text('SELECT * FROM staff_import_batches WHERE school_id=:sid AND id=:b FOR UPDATE'), params).mappings().first()

    def select_staff_import_rows(self, params):
        return self.connection.execute(text("SELECT id,normalized_payload,status FROM staff_import_rows WHERE school_id=:sid AND batch_id=:b AND status IN ('VALID','WARNING') ORDER BY row_number FOR UPDATE"), params).mappings().all()

    def select_staff_members_3(self, params):
        return self.connection.execute(text('SELECT 1 FROM staff_members WHERE school_id=:sid AND upper(employee_no)=upper(:no) LIMIT 1'), params).first()

    def update_staff_import_rows(self, params):
        return self.connection.execute(text("UPDATE staff_import_rows SET status='IMPORTED',imported_staff_id=:staff WHERE id=:id"), params)

    def update_staff_import_batches_2(self, params):
        return self.connection.execute(text("UPDATE staff_import_batches SET status='EXECUTED',executed_at=now(),version=version+1 WHERE id=:b"), params)

    def select_finance_charge_regularizations(self, params):
        return self.connection.execute(text("""SELECT fc.id,fc.net_amount,fc.paid_amount,COALESCE((SELECT sum(r.amount) FROM finance_charge_regularizations r WHERE r.school_id=fc.school_id AND r.charge_id=fc.id),0) outside_cash,ay.label,ft.label,fc.period_label
 FROM students s JOIN enrollments e ON e.student_id=s.id AND e.school_id=s.school_id JOIN academic_years ay ON ay.id=e.academic_year_id
 JOIN finance_charges fc ON fc.enrollment_id=e.id AND fc.school_id=e.school_id LEFT JOIN fee_types ft ON ft.id=fc.fee_type_id
 WHERE s.school_id=:sid AND upper(s.matricule)=upper(:m) AND (lower(ay.code)=lower(:y) OR lower(ay.label)=lower(:y))
 AND (lower(coalesce(ft.code,''))=lower(:f) OR lower(coalesce(ft.label,''))=lower(:f) OR lower(fc.label)=lower(:f))
 AND (CAST(:p AS text) IS NULL OR lower(coalesce(fc.period_label,''))=lower(:p)) AND fc.currency=:cur AND fc.status='ACTIVE' LIMIT 3"""), params).mappings().all()

    def select_financial_history_import_ledger(self, params):
        return self.connection.execute(text("SELECT 1 FROM financial_history_import_ledger WHERE school_id=:sid AND historical_reference=:r AND amount=:a AND currency=:c LIMIT 1"), params).first()

    def select_finance_charges(self, params):
        return self.connection.execute(text("SELECT enrollment_id,fee_type_id,currency,periodicity,coalesce(period_order,0) po FROM finance_charges WHERE id=:c AND school_id=:sid"), params).mappings().first()

    def select_finance_charge_regularizations_2(self, params):
        return self.connection.execute(text("""SELECT fc.id,coalesce(fc.period_label,fc.label) label,GREATEST(fc.net_amount-finance_charge_decision_amount(fc.id)-fc.paid_amount
   -COALESCE((SELECT sum(r.amount) FROM finance_charge_regularizations r WHERE r.charge_id=fc.id),0),0) due
   FROM finance_charges fc WHERE fc.school_id=:sid AND fc.enrollment_id=:e AND fc.fee_type_id=:f AND fc.currency=:cur AND fc.status='ACTIVE' AND coalesce(fc.period_order,0)>=:po
   ORDER BY coalesce(fc.period_order,0),fc.due_date"""), params).mappings().all()

    def select_financial_history_import_rows(self, params):
        return self.connection.execute(text("SELECT normalized_payload FROM financial_history_import_rows WHERE id=:id AND school_id=:sid"), params).scalar_one_or_none()

    def insert_financial_history_import_batches(self, params):
        return self.connection.execute(text("INSERT INTO financial_history_import_batches(id,school_id,filename,source_format,created_by) VALUES(:id,:sid,:f,:fmt,:u)"), params)

    def insert_financial_history_import_rows(self, params):
        return self.connection.execute(text("INSERT INTO financial_history_import_rows(school_id,batch_id,row_number,payload,normalized_payload,status,issues) VALUES(:sid,:b,:rn,CAST(:p AS jsonb),CAST(:n AS jsonb),:st,CAST(:i AS jsonb))"), params)

    def update_financial_history_import_batches(self, params):
        return self.connection.execute(text("UPDATE financial_history_import_batches SET total_rows=:t,valid_rows=:v,warning_rows=:w,error_rows=:e,status=CASE WHEN :e=0 THEN 'READY' ELSE 'ANALYZED' END WHERE id=:b"), params)

    def select_financial_history_import_batches(self, params):
        return self.connection.execute(text('SELECT * FROM financial_history_import_batches WHERE school_id=:sid AND id=:b FOR UPDATE'), params).mappings().first()

    def select_financial_history_import_rows_2(self, params):
        return self.connection.execute(text("SELECT id,normalized_payload,status FROM financial_history_import_rows WHERE school_id=:sid AND batch_id=:b AND status IN('VALID','WARNING') ORDER BY row_number FOR UPDATE"), params).mappings().all()

    def select_finance_charge_regularizations_3(self, params):
        return self.connection.execute(text("""SELECT fc.net_amount,fc.paid_amount,
     finance_charge_decision_amount(fc.id) decisions,
     coalesce((SELECT sum(r.amount) FROM finance_charge_regularizations r WHERE r.school_id=fc.school_id AND r.charge_id=fc.id),0) outside_cash
     FROM finance_charges fc WHERE fc.school_id=:sid AND fc.id=:ch AND fc.status='ACTIVE' FOR UPDATE OF fc"""), params).mappings().first()

    def insert_finance_charge_regularizations(self, params):
        return self.connection.execute(text("INSERT INTO finance_charge_regularizations(id,school_id,charge_id,amount,reason,reference,actor_user_id,created_at) VALUES(:id,:sid,:ch,:a,:reason,:ref,:u,:dt)"), params)

    def insert_financial_history_import_ledger(self, params):
        return self.connection.execute(text("INSERT INTO financial_history_import_ledger(school_id,batch_id,row_id,charge_id,regularization_id,historical_paid_on,historical_reference,amount,currency) VALUES(:sid,:b,:row,:ch,:r,:d,:ref,:a,:c)"), params)

    def update_financial_history_import_rows(self, params):
        return self.connection.execute(text("UPDATE financial_history_import_rows SET status='IMPORTED',imported_regularization_id=COALESCE(imported_regularization_id,:r) WHERE id=:id"), params)

    def update_financial_history_import_batches_2(self, params):
        return self.connection.execute(text("UPDATE financial_history_import_batches SET status='EXECUTED',executed_at=now(),version=version+1 WHERE id=:b"), params)

    def count_student_import_batches(self, params):
        return self.connection.execute(text('SELECT count(*) FROM student_import_batches WHERE school_id=:sid'), params).scalar_one()

    def select_student_import_batches_3(self, params):
        return self.connection.execute(text('SELECT id,filename,source_format,status,total_rows,valid_rows,warning_rows,error_rows,created_at,executed_at FROM student_import_batches WHERE school_id=:sid ORDER BY created_at DESC,id DESC LIMIT :lim OFFSET :off'), params).mappings().all()

    def count_staff_import_batches(self, params):
        return self.connection.execute(text('SELECT count(*) FROM staff_import_batches WHERE school_id=:sid'), params).scalar_one()

    def select_staff_import_batches_2(self, params):
        return self.connection.execute(text('SELECT id,filename,source_format,status,total_rows,valid_rows,warning_rows,error_rows,created_at,executed_at FROM staff_import_batches WHERE school_id=:sid ORDER BY created_at DESC,id DESC LIMIT :lim OFFSET :off'), params).mappings().all()

    def count_financial_history_import_batches(self, params):
        return self.connection.execute(text('SELECT count(*) FROM financial_history_import_batches WHERE school_id=:sid'), params).scalar_one()

    def select_financial_history_import_batches_2(self, params):
        return self.connection.execute(text('SELECT id,filename,source_format,status,total_rows,valid_rows,warning_rows,error_rows,created_at,executed_at FROM financial_history_import_batches WHERE school_id=:sid ORDER BY created_at DESC,id DESC LIMIT :lim OFFSET :off'), params).mappings().all()

    def select_student_import_batches_4(self, params):
        return self.connection.execute(text('SELECT id,filename,status,total_rows,valid_rows,warning_rows,error_rows,created_at FROM student_import_batches WHERE school_id=:sid AND id=:bid'), params).mappings().first()

    def select_student_import_rows_2(self, params):
        return self.connection.execute(text('SELECT row_number,status,issues,payload FROM student_import_rows WHERE school_id=:sid AND batch_id=:bid ORDER BY row_number'), params).mappings().all()

    def select_staff_import_batches_3(self, params):
        return self.connection.execute(text('SELECT id,filename,status,total_rows,valid_rows,warning_rows,error_rows,created_at FROM staff_import_batches WHERE school_id=:sid AND id=:bid'), params).mappings().first()

    def select_staff_import_rows_2(self, params):
        return self.connection.execute(text('SELECT row_number,status,issues,payload FROM staff_import_rows WHERE school_id=:sid AND batch_id=:bid ORDER BY row_number'), params).mappings().all()

    def select_financial_history_import_batches_3(self, params):
        return self.connection.execute(text('SELECT id,filename,status,total_rows,valid_rows,warning_rows,error_rows,created_at FROM financial_history_import_batches WHERE school_id=:sid AND id=:bid'), params).mappings().first()

    def select_financial_history_import_rows_3(self, params):
        return self.connection.execute(text('SELECT row_number,status,issues,payload FROM financial_history_import_rows WHERE school_id=:sid AND batch_id=:bid ORDER BY row_number'), params).mappings().all()

    def select_student_import_batches_5(self, params):
        return self.connection.execute(text('SELECT id,status FROM student_import_batches WHERE school_id=:sid AND id=:bid FOR UPDATE'), params).mappings().first()

    def select_staff_import_batches_4(self, params):
        return self.connection.execute(text('SELECT id,status FROM staff_import_batches WHERE school_id=:sid AND id=:bid FOR UPDATE'), params).mappings().first()

    def select_financial_history_import_batches_4(self, params):
        return self.connection.execute(text('SELECT id,status FROM financial_history_import_batches WHERE school_id=:sid AND id=:bid FOR UPDATE'), params).mappings().first()

    def cancel_batch(self, params, *, kind):
        table = {"students": "student_import_batches", "staff": "staff_import_batches",
                 "finance-history": "financial_history_import_batches"}[kind]
        return self.connection.execute(text(f"UPDATE {table} SET status='CANCELLED',version=version+1 WHERE school_id=:sid AND id=:bid"), params)
