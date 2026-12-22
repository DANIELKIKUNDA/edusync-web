"""Financial reports in PostgreSQL: templates, official numbers and their archive, history of what was issued."""
from __future__ import annotations

import json

from sqlalchemy import text

from edusync.adapters.postgres_periodic_reports import PostgresPeriodicReportsRepository
from edusync.modules.documents.application.object_store import archive_official_pdf_strict, discard_official_pdf, read_official_pdf


class _School:
    def __init__(self, conn, actor):
        self.conn, self.actor, self.school_id = conn, actor, actor.school_id

    def _run(self, sql, **params):
        return self.conn.execute(text(sql), {"s": str(self.school_id), **params})

    def _one(self, sql, **params):
        row = self._run(sql, **params).mappings().first()
        return dict(row) if row else None

    def _rows(self, sql, **params):
        return [dict(r) for r in self._run(sql, **params).mappings().all()]


class PostgresReportTemplates(_School):
    def enabled(self):
        return self._rows("""SELECT id,code,label,description,scope_mode,sections,system_template,enabled FROM finance_report_templates
            WHERE school_id=:s AND enabled ORDER BY label""")

    def by_code(self, code):
        return self._one("SELECT code,label,scope_mode,sections FROM finance_report_templates WHERE school_id=:s AND code=:c AND enabled", c=code)

    def add(self, code, label, description, scope_mode, sections):
        return self._one("""INSERT INTO finance_report_templates(school_id,code,label,description,scope_mode,sections) VALUES(:s,:c,:l,:d,:m,CAST(:j AS jsonb))
            ON CONFLICT (school_id,code) DO NOTHING RETURNING id,code,label,description,scope_mode,sections,system_template,enabled""",
                         c=code, l=label, d=description, m=scope_mode, j=json.dumps(sections))

    def collections(self, start, end, currency, *, own_cash_only):
        # Cashier scope and section scope are independent restrictions (logical AND).
        scope_where, scope_params = PostgresPeriodicReportsRepository._scope_clause(self.actor.scopes_for("finance.reports.periodic.generate"))
        params = {"s": str(self.school_id), "a": start, "b": end, "cur": currency, **scope_params}
        own = ""
        if own_cash_only:
            own, params["mid"] = " AND cs.membership_id=:mid", str(self.actor.membership_id)
        stmt = PostgresPeriodicReportsRepository._scoped_sql("""SELECT COALESCE(ft.label,ch.label,'Autres encaissements') category,
              COALESCE(sum(COALESCE(pa.amount,fp.amount)),0) amount,count(DISTINCT fp.id) operations
              FROM finance_payments fp JOIN finance_cash_sessions cs ON cs.id=fp.cash_session_id
              LEFT JOIN finance_payment_allocations pa ON pa.payment_id=fp.id
              LEFT JOIN finance_charges ch ON ch.id=pa.charge_id LEFT JOIN fee_types ft ON ft.id=ch.fee_type_id
              LEFT JOIN enrollments e ON e.id=fp.enrollment_id
              LEFT JOIN school_classes sc_scope ON sc_scope.id=e.class_id
              LEFT JOIN school_sections ss_scope ON ss_scope.id=sc_scope.section_id
              WHERE fp.school_id=:s AND fp.currency=:cur AND (fp.created_at AT TIME ZONE 'Africa/Lubumbashi')::date BETWEEN :a AND :b
                AND NOT EXISTS (SELECT 1 FROM finance_payment_reversals rv WHERE rv.payment_id=fp.id)
                AND """ + scope_where + own + " GROUP BY 1 ORDER BY 1", scope_params)
        return [dict(r) for r in self.conn.execute(stmt, params).mappings().all()]


class PostgresReportRegister(_School):
    def __init__(self, conn, actor, rows):
        super().__init__(conn, actor)
        self.rows = rows

    def hold(self, request_key):
        self._run("SELECT pg_advisory_xact_lock(hashtextextended(:k,0))", k=f"official-report:{self.school_id}:{request_key}")

    def issued_for(self, request_key):
        return self._one("""SELECT r.report_label,r.profile_code,r.period_type,r.start_date,r.end_date,r.generated_by,r.document_generation_id,g.object_key
            FROM finance_generated_reports r LEFT JOIN generated_documents g ON g.id=r.document_generation_id
            WHERE r.school_id=:s AND r.request_key=:k""", k=request_key)

    def register(self, request, report):
        return self.rows.register(self.school_id, user_id=request.user_id, profile_code=request.profile_code, period_type=request.period_type,
                                  start_date=request.start, end_date=request.end, report=report, request_key=request.request_key)

    def attach(self, report_id, generation_id):
        self._run("UPDATE finance_generated_reports SET document_generation_id=:g WHERE school_id=:s AND id=:i", g=generation_id, i=report_id)


class OfficialPdfArchive:
    """Object storage does not follow the database: `undo` removes the file when the transaction did not go through."""

    def __init__(self, conn, actor, capability):
        self.conn, self.actor, self.capability, self._stored = conn, actor, capability, None

    def store(self, data, *, document_code, title, file_name):
        generation_id, self._stored = archive_official_pdf_strict(self.conn, self.actor, data=data, document_code=document_code, title=title, file_name=file_name,
                                                                  required_capability=self.capability)
        return generation_id

    def read(self, object_key):
        return read_official_pdf(object_key, self.actor.school_id)

    def undo(self):
        if self._stored:
            discard_official_pdf(self._stored)


class PostgresReportHistory(_School):
    def official(self):
        return PostgresPeriodicReportsRepository(self.conn).generated(self.school_id)

    def archived(self, capabilities):
        return self._rows("""SELECT g.id,g.title,g.document_code,g.generated_at FROM generated_documents g
            WHERE g.school_id=:s AND g.format='PDF' AND g.required_capability=ANY(CAST(:caps AS text[]))
              AND (g.document_code LIKE 'finance.reports.%' OR g.document_code LIKE 'finance.recovery.%' OR g.document_code='finance.cash.journal')
              AND NOT EXISTS (SELECT 1 FROM finance_generated_reports r WHERE r.school_id=g.school_id AND r.document_generation_id=g.id)
            ORDER BY g.generated_at DESC LIMIT 200""", caps=list(capabilities))


def people_names(platform_db, ids):
    """Accounts live outside the school data: a former cashier keeps a name in the reports."""
    with platform_db.platform_transaction() as conn:
        return {str(r[0]): r[1] for r in conn.execute(text("SELECT id,full_name FROM users WHERE id=ANY(CAST(:ids AS uuid[]))"), {"ids": list(ids)}).all()}
