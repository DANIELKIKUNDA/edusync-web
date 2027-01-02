"""The figures of the question engine: the queries of the screens, called as the screens call them."""
from __future__ import annotations

from datetime import date, timedelta
from functools import cache
from uuid import UUID

from edusync.adapters.postgres_attendance import PostgresRegister
from edusync.adapters.postgres_effectifs import PostgresEffectifsRepository
from edusync.adapters.postgres_finance_recovery import PostgresFinanceRecoveryRepository
from edusync.adapters.postgres_periodic_reports import PostgresPeriodicReportsRepository
from edusync.adapters.postgres_personnel import PostgresPersonnelRepository
from edusync.adapters.postgres_question_training import PostgresNotebookReads
from edusync.adapters.postgres_recovery_cash import PostgresCashMovements
from edusync.adapters.postgres_schooling import PostgresSchoolingRepository
from edusync.adapters.postgres_school_modules import PostgresSchoolModules
from edusync.adapters.postgres_settings import PostgresSettingsRepository
from edusync.adapters.postgres_stewardship import PostgresStewardshipReads
from edusync.modules.attendance.application.queries import AttendanceQueries
from edusync.modules.attendance.domain.rights import READ, TAKE, WRITE, Member
from edusync.modules.finance_recovery.application.queries import RecoveryQueries
from edusync.modules.questions.domain.answer import SHOWN
from edusync.modules.questions.domain.answer_people import Person
from edusync.modules.school_modules.domain.catalog import PEDAGOGY
from edusync.modules.questions.domain.question import Fee, SchoolClass
from edusync.modules.questions.domain.rights import ACCOUNT, BY_CLASS, PUPILS, RECOVERY, STAFF
from edusync.shared.infrastructure.school_time import school_now


class SchoolQuestionReads:
    def __init__(self, conn, actor, platform_db) -> None:
        self.actor, self.school_id, self.platform_db, self.conn = actor, actor.school_id, platform_db, conn
        self.counts = PostgresEffectifsRepository(conn)
        self.recovery = RecoveryQueries(PostgresFinanceRecoveryRepository(conn), actor.school_id, actor.scopes_for(RECOVERY))
        self.cash = PostgresCashMovements(conn, actor.school_id)
        self.classes = cache(self.classes)
        self._year = self.counts.year(self.school_id, None)

    def today(self) -> date:
        return school_now().date()

    def school_name(self) -> str:
        return self.counts.school_identity(self.school_id)["name"]

    def sayings(self):
        with self.platform_db.platform_transaction() as conn:
            return PostgresNotebookReads(conn).sayings()

    def year(self):
        return (self._year["start_date"], self._year["end_date"]) if self._year else None

    def year_id(self):
        return str(self._year["id"]) if self._year else None

    def classes(self, right):
        if not self._year:
            return ()
        rows = self.counts.classes(self.school_id, self._year["id"], scopes=self.actor.scopes_for(right), scope="ALL")
        return tuple(SchoolClass(str(r["id"]), r["label"], r["section_code"], r["section_label"], r["option_label"], r["option_code"]) for r in rows)

    def whole_school(self, right):
        return any(kind == "SCHOOL" for kind, _ in self.actor.scopes_for(right))

    def fees(self):
        if not self._year:
            return ()
        return tuple(Fee(str(f["id"]), f["label"], tuple((p["order"], p["label"] or "") for p in f["periods"])) for f in self.recovery.fees(self._year["id"], None))

    def due(self, currency, fee_id, period_order):
        return self.recovery.direction_report(self._year["id"], currency, UUID(fee_id) if fee_id else None, period_order, self.today())[2]

    def received(self, start, end, fee):
        if fee is None:
            return {c: r["year"] for c, r in self.cash.received(self._year["id"], end, start).items()} or {"CDF": 0}
        out = {"CDF": 0}
        for r in self.cash.received_by_fee(self._year["id"], end, start):
            if r["fee"] == fee:
                out[r["currency"]] = r["year"]
        return out

    def received_by_fee(self, start, end):
        return [{"currency": r["currency"], "fee": r["fee"], "amount": r["year"]} for r in self.cash.received_by_fee(self._year["id"], end, start)]

    def setup(self):
        with self.platform_db.platform_transaction() as conn:      # the tenant role cannot read the commercial tables
            pedagogy = PostgresSchoolModules(conn).has(self.school_id, PEDAGOGY)
        return [(i.code, i.label, i.state, i.detail) for i in PostgresSettingsRepository(self.conn).readiness(self.school_id, pedagogy=pedagogy)[0].items]

    def staff(self):
        count = PostgresPersonnelRepository(self.conn).count_staff
        return {k: count(self.school_id, status="ACTIVE", category=k, scopes=self.actor.scopes_for(STAFF)) for k in (None, "ENSEIGNANT", "ADMINISTRATIF", "OUVRIER")}

    def low_stock(self):
        return PostgresStewardshipReads(self.conn, self.school_id).items_under_threshold(SHOWN, 0)

    def spent(self, start, end):
        out: dict = {}
        for n in range((end - start).days + 1):
            for currency, amount in self.cash.expenses(start + timedelta(days=n)).items():
                out[currency] = out.get(currency, 0) + amount
        return out

    def roster(self):
        rows = self.counts.roster(self.school_id, self._year["id"], scopes=self.actor.scopes_for(BY_CLASS), scope="ALL")
        return tuple(Person(str(r["enrollment_id"]), r["name"], str(r["class_id"]), r["class_label"], r["gender"], r["birth_date"]) for r in rows)

    def headcounts(self):
        return self.counts.counts(self.school_id, self._year["id"], scopes=self.actor.scopes_for(BY_CLASS), scope="ALL", group_by="class")

    def headcounts_then(self, start, end):
        return self.counts.between(self.school_id, self._year["id"], start, end, scopes=self.actor.scopes_for(BY_CLASS), scope="ALL")

    def absences(self, start, end):
        a = self.actor
        member = Member(a.permissions, a.scopes_for(TAKE), a.scopes_for(READ), a.scopes_for(WRITE))
        return AttendanceQueries(PostgresRegister(self.conn, a, self.platform_db), member, self.today()).report(start, end)

    def charges(self, student_id):
        try:
            return PostgresPeriodicReportsRepository(self.conn).student_account(self.school_id, UUID(student_id), scopes=self.actor.scopes_for(ACCOUNT))["charges"]
        except LookupError:
            return None

    def pupils(self, word):
        rows = PostgresSchoolingRepository(self.conn).list_students(self.school_id, scopes=self.actor.scopes_for(PUPILS), q=word, academic_year_id=self._year["id"], limit=500, offset=0)
        return [{"student_id": str(r["id"]), "enrollment_id": r["enrollment_id"], "class_label": r["class_label"], "name": " ".join(filter(None, (r["last_name"], r["middle_name"], r["first_name"])))} for r in rows]
