"""Imports in PostgreSQL: the analysis of a file, the batches, and where the imported people and payments go."""
from __future__ import annotations

from uuid import uuid4

from sqlalchemy import text

from edusync.adapters.postgres_personnel import PostgresPersonnelRepository
from edusync.adapters.postgres_repositories import PostgresAuditRepository, PostgresOutboxRepository
from edusync.adapters.postgres_schooling import PostgresSchoolingRepository
from edusync.adapters.postgres_schooling_parity import PostgresSchoolingParityRepository
from edusync.modules.audit.domain.audit import AuditRecord
from edusync.modules.migration_import.application.commands import CancelImportHandler, ImportPastPaymentsHandler, ImportPeopleHandler
from edusync.modules.migration_import.application.queries import ImportQueries
from edusync.modules.migration_import.domain.batches import ImportBatch, ImportRow
from edusync.modules.sync.domain.outbox import OutboxMessage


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

    def insert_financial_history_import_batches(self, params):
        return self.connection.execute(text("INSERT INTO financial_history_import_batches(id,school_id,filename,source_format,created_by) VALUES(:id,:sid,:f,:fmt,:u)"), params)

    def insert_financial_history_import_rows(self, params):
        return self.connection.execute(text("INSERT INTO financial_history_import_rows(school_id,batch_id,row_number,payload,normalized_payload,status,issues) VALUES(:sid,:b,:rn,CAST(:p AS jsonb),CAST(:n AS jsonb),:st,CAST(:i AS jsonb))"), params)

    def update_financial_history_import_batches(self, params):
        return self.connection.execute(text("UPDATE financial_history_import_batches SET total_rows=:t,valid_rows=:v,warning_rows=:w,error_rows=:e,status=CASE WHEN :e=0 THEN 'READY' ELSE 'ANALYZED' END WHERE id=:b"), params)


# kind → (table of the batches, table of the lines, entity of the journal)
_TABLES = {"students": ("student_import_batches", "student_import_rows", "STUDENT"), "staff": ("staff_import_batches", "staff_import_rows", "STAFF"),
           "finance-history": ("financial_history_import_batches", "financial_history_import_rows", "FINANCIAL_HISTORY")}


class PostgresBatchBook:
    def __init__(self, connection):
        self.connection = connection

    def _run(self, sql, **params):
        return self.connection.execute(text(sql), params)

    def locked(self, kind, school_id, batch_id):
        year = ", academic_year_id" if kind == "students" else ""
        r = self._run(f"SELECT id, status, valid_rows, warning_rows, error_rows{year} FROM {_TABLES[kind][0]} WHERE school_id=:sid AND id=:b FOR UPDATE",
                      sid=school_id, b=batch_id).mappings().first()
        return ImportBatch(**r) if r else None

    def rows(self, kind, school_id, batch_id):
        rows = self._run(f"SELECT id, status, normalized_payload FROM {_TABLES[kind][1]} WHERE school_id=:sid AND batch_id=:b AND status IN ('VALID','WARNING') "
                         "ORDER BY row_number FOR UPDATE", sid=school_id, b=batch_id)
        return [ImportRow(r[0], r[1], dict(r[2])) for r in rows]

    def close(self, kind, batch_id):
        self._run(f"UPDATE {_TABLES[kind][0]} SET status='EXECUTED',executed_at=now(),version=version+1 WHERE id=:b", b=batch_id)

    def cancel(self, kind, school_id, batch_id):
        self._run(f"UPDATE {_TABLES[kind][0]} SET status='CANCELLED',version=version+1 WHERE school_id=:sid AND id=:b", sid=school_id, b=batch_id)

    def recent_students(self, school_id, limit):
        return self._run("""SELECT id,academic_year_id,filename,source_format,status,total_rows,valid_rows,warning_rows,error_rows,created_at,executed_at
            FROM student_import_batches WHERE school_id=:sid ORDER BY created_at DESC LIMIT :lim""", sid=school_id, lim=limit).mappings().all()

    def history(self, kind, school_id, limit, offset):
        table = _TABLES[kind][0]
        total = self._run(f"SELECT count(*) FROM {table} WHERE school_id=:sid", sid=school_id).scalar_one()
        return total, self._run(f"""SELECT id,filename,source_format,status,total_rows,valid_rows,warning_rows,error_rows,created_at,executed_at FROM {table}
            WHERE school_id=:sid ORDER BY created_at DESC,id DESC LIMIT :lim OFFSET :off""", sid=school_id, lim=limit, off=offset).mappings().all()

    def report(self, kind, school_id, batch_id):
        batches, lines, _ = _TABLES[kind]
        batch = self._run(f"SELECT id,filename,status,total_rows,valid_rows,warning_rows,error_rows,created_at FROM {batches} WHERE school_id=:sid AND id=:b",
                          sid=school_id, b=batch_id).mappings().first()
        return batch, self._run(f"SELECT row_number,status,issues,payload FROM {lines} WHERE school_id=:sid AND batch_id=:b ORDER BY row_number", sid=school_id, b=batch_id).mappings().all()

    def history_line(self, school_id, row_id):
        return self._run("SELECT normalized_payload FROM financial_history_import_rows WHERE id=:id AND school_id=:sid", id=row_id, sid=school_id).scalar_one_or_none()


class PostgresPeopleRegister:
    def __init__(self, connection):
        self.connection, self.schooling, self.personnel = connection, PostgresSchoolingRepository(connection), PostgresPersonnelRepository(connection)

    def pupil_exists(self, school_id, last_name, middle_name, first_name):
        return bool(self.connection.execute(text("""SELECT 1 FROM students WHERE school_id=:sid AND lower(last_name)=:a AND lower(middle_name)=:b AND lower(first_name)=:c LIMIT 1"""),
                                            {"sid": school_id, "a": last_name, "b": middle_name, "c": first_name}).first())

    def add_pupil(self, row_id, pupil):
        school_id = pupil.family.school_id
        self.schooling.create_family(pupil.family)
        if pupil.guardian:
            self.schooling.create_guardian(pupil.guardian)
            self.schooling.link_guardian(school_id, family_id=pupil.family.id, guardian_id=pupil.guardian.id, role="TUTEUR", is_primary=True)
        self.schooling.create_student(pupil.student)
        self.schooling.create_enrollment(pupil.enrollment)
        self.connection.execute(text("UPDATE student_import_rows SET status='IMPORTED',imported_student_id=:s,imported_enrollment_id=:e WHERE id=:id"),
                                {"s": pupil.student.id, "e": pupil.enrollment.id, "id": row_id})

    def employee_exists(self, school_id, employee_no):
        return bool(self.connection.execute(text("SELECT 1 FROM staff_members WHERE school_id=:sid AND upper(employee_no)=upper(:no) LIMIT 1"), {"sid": school_id, "no": employee_no}).first())

    def add_staff(self, row_id, member):
        self.personnel.create_staff(member)
        self.connection.execute(text("UPDATE staff_import_rows SET status='IMPORTED',imported_staff_id=:staff WHERE id=:id"), {"staff": member.id, "id": row_id})


class PostgresPastPaymentLedger:
    def __init__(self, connection):
        self.connection = connection

    def _run(self, sql, **params):
        return self.connection.execute(text(sql), params)

    def charge(self, school_id, charge_id):
        return self._run("""SELECT fc.net_amount,fc.paid_amount, finance_charge_decision_amount(fc.id) decisions,
            coalesce((SELECT sum(r.amount) FROM finance_charge_regularizations r WHERE r.school_id=fc.school_id AND r.charge_id=fc.id),0) outside_cash
            FROM finance_charges fc WHERE fc.school_id=:sid AND fc.id=:ch AND fc.status='ACTIVE' FOR UPDATE OF fc""", sid=school_id, ch=charge_id).mappings().first()

    def reference_known(self, school_id, reference, amount, currency):
        return bool(self._run("SELECT 1 FROM financial_history_import_ledger WHERE school_id=:sid AND historical_reference=:r AND amount=:a AND currency=:c LIMIT 1",
                              sid=school_id, r=reference, a=amount, c=currency).first())

    def settle(self, school_id, row, part, *, reason, by):
        new_id = uuid4()
        self._run("""INSERT INTO finance_charge_regularizations(id,school_id,charge_id,amount,reason,reference,actor_user_id,created_at)
            VALUES(:id,:sid,:ch,:a,:reason,:ref,:u,:dt)""", id=new_id, sid=school_id, ch=part.charge_id, a=part.amount, reason=reason, ref=row.data.get("reference"), u=by, dt=row.data["paid_on"])
        self._run("""UPDATE financial_history_import_rows SET status='IMPORTED',imported_regularization_id=COALESCE(imported_regularization_id,:r) WHERE id=:id""", r=new_id, id=row.id)
        return new_id

    def note(self, school_id, batch_id, row, charge_id, settlement_id):
        n = row.data
        self._run("""INSERT INTO financial_history_import_ledger(school_id,batch_id,row_id,charge_id,regularization_id,historical_paid_on,historical_reference,amount,currency)
            VALUES(:sid,:b,:row,:ch,:r,:d,:ref,:a,:c)""", sid=school_id, b=batch_id, row=row.id, ch=charge_id, r=settlement_id, d=n["paid_on"], ref=n.get("reference"),
                  a=n["amount"], c=n["currency"])


class PostgresImportJournal:
    def __init__(self, connection):
        self.audit, self.outbox = PostgresAuditRepository(connection), PostgresOutboxRepository(connection)

    def _trace(self, actor, action, entity, batch_id, data, key=None):
        self.audit.append(AuditRecord(action=action, entity_type=entity, entity_id=batch_id, actor_user_id=actor.user_id, membership_id=actor.membership_id,
                                      school_id=actor.school_id, source=actor.source, new_data=data, correlation_id=actor.correlation_id, idempotency_key=key))

    def executed(self, actor, kind, batch_id, *, audit, event, key=None):
        name = _TABLES[kind][2]
        self._trace(actor, f"{name}_IMPORT_EXECUTED", f"{name.lower()}_import_batch", batch_id, audit, key)
        once = {"correlation_id": actor.correlation_id, "deduplication_key": f"import:{batch_id}"} if kind == "students" else {}
        self.outbox.add(OutboxMessage(event_type=f"{name}_IMPORT_EXECUTED", aggregate_type=f"{name.lower()}_import_batch", aggregate_id=batch_id, school_id=actor.school_id, payload=event, **once))

    def cancelled(self, actor, kind, batch_id, reason):
        self._trace(actor, "IMPORT_BATCH_CANCELLED", "import_batch", batch_id, {"kind": kind, "reason": reason})


def import_people(connection) -> ImportPeopleHandler:
    return ImportPeopleHandler(PostgresBatchBook(connection), PostgresPeopleRegister(connection), PostgresImportJournal(connection))


def import_past_payments(connection) -> ImportPastPaymentsHandler:
    return ImportPastPaymentsHandler(PostgresBatchBook(connection), PostgresPastPaymentLedger(connection), PostgresImportJournal(connection))


def cancel_import(connection) -> CancelImportHandler:
    return CancelImportHandler(PostgresBatchBook(connection), PostgresImportJournal(connection))


def import_queries(connection) -> ImportQueries:
    return ImportQueries(PostgresBatchBook(connection), PostgresSchoolingParityRepository(connection))
