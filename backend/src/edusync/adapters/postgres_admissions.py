"""Enrollment conditions, dossiers, benefits and register of enrollments in PostgreSQL."""
from __future__ import annotations

import json
from decimal import Decimal

from sqlalchemy import text

from edusync.adapters.postgres_fee_schedules import PostgresFeeScheduleRepository, apply_discount
from edusync.adapters.postgres_finance_checkout import PostgresFinanceCheckoutRepository
from edusync.adapters.postgres_financial_decisions import PostgresFinancialDecisionsRepository
from edusync.adapters.postgres_schooling import PostgresSchoolingRepository
from edusync.modules.alerts.application.school_alerts import waiver_requested
from edusync.modules.schooling.domain.models import BenefitKind, StudentBenefit


class _School:
    def __init__(self, conn, actor):
        self.conn, self.actor, self.school_id = conn, actor, actor.school_id
        self.schooling = PostgresSchoolingRepository(conn)

    def _run(self, sql, **params):
        return self.conn.execute(text(sql), {"s": self.school_id, **params})

    def _one(self, sql, **params):
        row = self._run(sql, **params).mappings().first()
        return dict(row) if row else None

    def _rows(self, sql, **params):
        return [dict(r) for r in self._run(sql, **params).mappings().all()]

    def active_year(self):
        return self.schooling.active_year(self.school_id)


class PostgresAdmissionDesk(_School):
    def __init__(self, conn, actor):
        super().__init__(conn, actor)
        self.fees = PostgresFeeScheduleRepository(conn)

    def policy(self):
        return self.schooling.enrollment_policy(self.school_id)

    def open_classes(self):
        return self._rows("""SELECT c.id,c.label FROM school_classes c JOIN academic_years y ON y.id=c.academic_year_id AND y.school_id=c.school_id
            WHERE c.school_id=:s AND c.enabled AND y.status='ACTIVE' ORDER BY c.label""")

    def charge(self, enrollment_id):
        return self.fees.generate_charges_for_enrollment(self.school_id, enrollment_id)[0]

    def pupil(self, enrollment_id):
        return self._one("""SELECT s.id AS student_id, trim(concat_ws(' ',s.last_name,s.middle_name,s.first_name)) AS name,
            c.label AS class_label FROM enrollments en JOIN students s ON s.id=en.student_id AND s.school_id=en.school_id
            JOIN school_classes c ON c.id=en.class_id WHERE en.school_id=:s AND en.id=:e""", e=enrollment_id)

    def due(self, enrollment_id):
        return self.fees.registration_bundle_due(self.school_id, enrollment_id)

    def collect(self, family_id, lines, key, mode, reference):
        return PostgresFinanceCheckoutRepository(self.conn).family_collect(self.school_id, self.actor.user_id, self.actor.membership_id, family_id, lines, key, mode, reference)


class PostgresEnrollmentDossiers(_School):
    def add(self, year_id, label, children, form, waivers):
        return self._one("""INSERT INTO enrollment_dossiers(school_id,academic_year_id,label,children_count,payload,waivers,created_by)
            VALUES(:s,:y,:l,:n,CAST(:p AS jsonb),CAST(:w AS jsonb),:u) RETURNING *""", y=year_id, l=label, n=children, p=json.dumps(form), w=json.dumps(waivers),
                         u=self.actor.user_id)

    def get(self, dossier_id, *, lock=False):
        return self._one("SELECT * FROM enrollment_dossiers WHERE school_id=:s AND id=:i" + (" FOR UPDATE" if lock else ""), i=dossier_id)

    def listed(self, status):
        return self._rows("SELECT * FROM enrollment_dossiers WHERE school_id=:s AND status=:st ORDER BY created_at DESC LIMIT 200", st=status)

    def set_waivers(self, dossier_id, waivers):
        return self._one("""UPDATE enrollment_dossiers SET waivers=CAST(:w AS jsonb),version=version+1,updated_at=now()
            WHERE school_id=:s AND id=:i RETURNING *""", w=json.dumps(waivers), i=dossier_id)

    def complete(self, dossier_id, family_id):
        self._run("""UPDATE enrollment_dossiers SET status='COMPLETED',completed_by=:u,completed_at=now(),family_id=:f,version=version+1,updated_at=now()
            WHERE school_id=:s AND id=:i""", u=self.actor.user_id, f=family_id, i=dossier_id)

    def cancel(self, dossier_id, reason):
        return self._one("""UPDATE enrollment_dossiers SET status='CANCELLED',cancelled_by=:u,cancelled_at=now(),cancel_reason=:r,version=version+1,updated_at=now()
            WHERE school_id=:s AND id=:i RETURNING *""", u=self.actor.user_id, r=reason, i=dossier_id)

    def ask_the_direction(self, dossier, names):
        waiver_requested(self.conn, school_id=self.school_id, dossier_label=dossier["label"], child_names=names, dossier_id=dossier["id"], actor_user_id=self.actor.user_id)


class PostgresBenefitDesk(_School):
    def fee_types(self):
        return [(r["code"], r["label"]) for r in self._rows("SELECT code,label FROM fee_types WHERE school_id=:s ORDER BY code")]

    def policy(self, year_id, kind):
        return self.schooling.benefit_policy(self.school_id, year_id, kind)

    def any_large_family_policy(self, year_id):
        return self._one("""SELECT p.enabled,y.label,y.id=:y AS this_year FROM school_benefit_policies p JOIN academic_years y ON y.id=p.academic_year_id
            WHERE p.school_id=:s AND p.benefit_type='LARGE_FAMILY' ORDER BY (y.id=:y) DESC,p.enabled DESC LIMIT 1""", y=year_id)

    def family_children(self, family_id, year_id):
        return self.schooling.count_family_enrolled_children(self.school_id, family_id, year_id)

    def family_beneficiaries(self, family_id, year_id):
        return self.schooling.count_benefits(self.school_id, year_id, "LARGE_FAMILY", family_id=family_id)

    def agent_beneficiaries(self, staff_id, year_id):
        return self.schooling.count_benefits(self.school_id, year_id, "STAFF_CHILD", staff_id=staff_id)

    def agents(self, year_id):
        return self._rows("""SELECT m.id,trim(concat_ws(' ',m.last_name,m.middle_name,m.first_name)) AS full_name,m.employee_no,
              (SELECT count(*) FROM student_benefits b WHERE b.school_id=m.school_id AND b.academic_year_id=:y AND b.kind='STAFF_CHILD'
                AND b.active AND b.source_reference=m.id::text) AS beneficiaries
            FROM staff_members m WHERE m.school_id=:s AND m.status='ACTIVE' ORDER BY m.last_name,m.first_name""", y=year_id)

    def enrollment(self, student_id):
        return self._one("""SELECT e.id,e.academic_year_id,s.family_id,s.status FROM enrollments e
            JOIN academic_years y ON y.id=e.academic_year_id AND y.status='ACTIVE' JOIN students s ON s.id=e.student_id AND s.school_id=e.school_id
            WHERE e.school_id=:s AND e.student_id=:st AND e.status='VALIDATED'""", st=student_id)

    def hold(self, source):
        self._run("SELECT pg_advisory_xact_lock(hashtextextended(:k,0))", k=f"benefit:{self.school_id}:{source}")

    def active_kinds(self, student_id, year_id):
        return [r["kind"] for r in self._rows("SELECT kind FROM student_benefits WHERE school_id=:s AND student_id=:st AND academic_year_id=:y AND active",
                                              st=student_id, y=year_id)]

    def agent_of(self, student_id):
        row = self._one("SELECT staff_id FROM staff_student_links WHERE school_id=:s AND student_id=:st AND active ORDER BY created_at LIMIT 1", st=student_id)
        return row["staff_id"] if row else None

    def add(self, *, student_id, year_id, kind, source, percent, fee_code, fee_codes, notes):
        return self.schooling.add_benefit(StudentBenefit(school_id=self.school_id, student_id=student_id, academic_year_id=year_id, kind=BenefitKind(kind),
                                                         source_reference=source, selected_explicitly=True, configured_percent=percent, applies_to_fee_code=fee_code,
                                                         applies_to_fee_codes=fee_codes, notes=notes))

    def end(self, student_id, year_id, kind, note):
        return self._one("""UPDATE student_benefits SET active=false,notes=concat_ws(' · ',notes,CAST(:r AS text)),updated_at=now(),version=version+1
            WHERE school_id=:s AND student_id=:st AND academic_year_id=:y AND kind=:k AND active
            RETURNING id,applies_to_fee_code,applies_to_fee_codes""", st=student_id, y=year_id, k=kind, r=note)

    def charges(self, enrollment_id):
        return self._rows("""SELECT fc.id,fc.net_amount,fc.gross_amount,fc.discount_amount,fc.paid_amount,upper(coalesce(ft.code,'')) fee_code,
                 coalesce((SELECT sum(r.amount) FROM finance_charge_regularizations r WHERE r.school_id=fc.school_id AND r.charge_id=fc.id),0) outside
              FROM finance_charges fc LEFT JOIN fee_types ft ON ft.id=fc.fee_type_id
             WHERE fc.school_id=:s AND fc.enrollment_id=:e AND fc.status='ACTIVE' FOR UPDATE OF fc""", e=enrollment_id)

    def discount(self, charge, percent):
        gross = charge["gross_amount"]
        if gross is None:
            gross = Decimal(str(charge["net_amount"])) + Decimal(str(charge["discount_amount"] or 0))
        g, pct, discount, net = apply_discount(Decimal(str(gross)), percent)
        self._run("""UPDATE finance_charges SET gross_amount=:g,discount_percent=:p,discount_amount=:d,net_amount=:n,updated_at=now()
            WHERE id=:i AND school_id=:s""", g=g, p=pct, d=discount, n=net, i=charge["id"])

    def recalculate(self, enrollment_id):
        PostgresFinancialDecisionsRepository(self.conn).recalculate(self.school_id, enrollment_id)

    def of_student(self, student_id):
        return self._rows("""SELECT b.kind,b.configured_percent,b.notes,b.updated_at FROM student_benefits b
            JOIN academic_years y ON y.id=b.academic_year_id AND y.status='ACTIVE' WHERE b.school_id=:s AND b.student_id=:st AND b.active ORDER BY b.kind""", st=student_id)

    def enabled_kinds(self):
        return [r["benefit_type"] for r in self._rows("""SELECT p.benefit_type FROM school_benefit_policies p JOIN academic_years y ON y.id=p.academic_year_id
            AND y.status='ACTIVE' WHERE p.school_id=:s AND p.enabled AND p.benefit_type IN ('LARGE_FAMILY','STAFF_CHILD') ORDER BY 1""")]


class PostgresEnrollmentRows(_School):
    def register(self, *, year_id, section_id, class_id, status, sections, classes):
        scope_sql, scope = "TRUE", {}
        if sections is not None or classes is not None:
            scope_sql, scope = "(upper(ss.code)=ANY(:secs) OR upper(sc.code)=ANY(:clss))", {"secs": sections or [], "clss": classes or []}
        return self._rows("""SELECT s.matricule, concat_ws(' ', s.last_name, s.middle_name, s.first_name) AS student, s.gender,
                sc.label AS class_label, ss.label AS section_label, o.label AS option_label, e.enrollment_kind, e.enrolled_on, e.status, y.label AS year_label,
                ss.id AS section_id, sc.id AS class_id
            FROM enrollments e
            JOIN students s ON s.id=e.student_id AND s.school_id=e.school_id
            JOIN school_classes sc ON sc.id=e.class_id AND sc.school_id=e.school_id
            JOIN school_sections ss ON ss.id=sc.section_id AND ss.school_id=sc.school_id
            LEFT JOIN school_options o ON o.id=sc.option_id AND o.school_id=sc.school_id
            JOIN academic_years y ON y.id=e.academic_year_id AND y.school_id=e.school_id
            WHERE e.school_id=:s AND ((CAST(:y AS uuid) IS NULL AND y.status='ACTIVE') OR e.academic_year_id=CAST(:y AS uuid))
              AND (CAST(:sec AS uuid) IS NULL OR ss.id=CAST(:sec AS uuid)) AND (CAST(:cls AS uuid) IS NULL OR sc.id=CAST(:cls AS uuid))
              AND (CAST(:st AS text) IS NULL OR e.status=CAST(:st AS text)) AND """ + scope_sql + """
            ORDER BY ss.label, sc.label, s.last_name, s.first_name LIMIT 5000""", y=year_id, sec=section_id, cls=class_id, st=status, **scope)
