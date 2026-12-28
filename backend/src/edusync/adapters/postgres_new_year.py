"""Preparing a school year, on PostgreSQL. A class of the new year is found again by its code."""
from __future__ import annotations

from sqlalchemy import text

from edusync.adapters.postgres_annual_policy_activation import activate_annual_policy
from edusync.adapters.postgres_annual_policy_admin import PostgresAnnualPolicyAdminRepository
from edusync.modules.settings.domain import new_year as ny
from edusync.modules.settings.ports.new_year import Price

# an open class of the source year (c) and its twin in the new one (t)
TWINS = """school_classes c JOIN school_classes t ON t.school_id=c.school_id AND t.academic_year_id=:to AND t.code=c.code
           WHERE c.school_id=:s AND c.academic_year_id=:y"""
COUNTS = {
    ny.CLASSES: "SELECT count(*) FROM school_classes WHERE school_id=:s AND academic_year_id=:y AND enabled AND status<>'ARCHIVED'",
    ny.PRICES: "SELECT count(*) FROM tariffs WHERE school_id=:s AND academic_year_id=:y AND enabled",
    ny.ARRIVALS: """SELECT count(*) FROM finance_exigibility_rules r JOIN finance_exigibility_policies p ON p.id=r.policy_id AND p.school_id=r.school_id
        WHERE p.school_id=:s AND p.academic_year_id=:y AND p.status='ACTIVE'""",
    ny.DISCOUNTS: "SELECT count(*) FROM school_benefit_policies WHERE school_id=:s AND academic_year_id=:y AND enabled",
    ny.ADMISSION: "SELECT count(*) FROM school_admission_conditions WHERE school_id=:s AND academic_year_id=:y AND active",
    ny.PROGRAMMES: "SELECT count(*) FROM pedagogy_programmes WHERE school_id=:s AND academic_year_id=:y AND status='VALIDATED'",
    ny.CRITERIA: "SELECT count(*) FROM pedagogy_deliberation_criteria WHERE school_id=:s AND academic_year_id=:y",
}


class PostgresNewYear:
    def __init__(self, conn, school_id):
        self.conn, self.s = conn, str(school_id)

    def _run(self, sql: str, **params):
        return self.conn.execute(text(sql), {"s": self.s, **{k: str(v) if v is not None else None for k, v in params.items()}})

    def span(self, year_id):
        r = self._run("SELECT start_date,end_date,status FROM academic_years WHERE school_id=:s AND id=:y", y=year_id).first()
        return ny.YearSpan(*r) if r else None

    def counts(self, year_id):
        return {kind: self._run(sql, y=year_id).scalar_one() for kind, sql in COUNTS.items()}

    def prices(self, year_id):
        return [Price(*r) for r in self._run("SELECT id,effective_from,status FROM tariffs WHERE school_id=:s AND academic_year_id=:y AND enabled ORDER BY id", y=year_id)]

    def copy_classes(self, source, target):
        return self._run("""INSERT INTO school_classes(school_id,academic_year_id,section_id,option_id,reference_code,code,label)
            SELECT school_id,CAST(:to AS uuid),section_id,option_id,reference_code,code,label FROM school_classes
            WHERE school_id=:s AND academic_year_id=:y AND enabled AND status<>'ARCHIVED'
            ON CONFLICT (school_id,academic_year_id,code) DO NOTHING""", y=source, to=target).rowcount

    def copy_price(self, price, target, effective_from, status):
        return self._run("""INSERT INTO tariffs(school_id,academic_year_id,fee_type_id,class_id,section_id,option_id,scope_type,scope_ref,effective_from,status,source_reference,
                   currency,amount,billing_months)
            SELECT p.school_id,CAST(:to AS uuid),p.fee_type_id,t.id,p.section_id,p.option_id,p.scope_type,CASE WHEN p.scope_type='CLASS' THEN t.id::text ELSE p.scope_ref END,
                   CAST(:day AS date),:status,p.source_reference,p.currency,p.amount,p.billing_months
            FROM tariffs p LEFT JOIN school_classes c ON c.id=p.class_id
            LEFT JOIN school_classes t ON t.school_id=p.school_id AND t.academic_year_id=CAST(:to AS uuid) AND t.code=c.code
            WHERE p.school_id=:s AND p.id=:p AND (p.class_id IS NULL OR t.id IS NOT NULL)
            ON CONFLICT DO NOTHING""", p=price, to=target, day=effective_from, status=status).rowcount > 0

    def copy_arrivals(self, source, target, by, in_force):
        """Through the same doors as the screen: a draft, checked again when it comes into force. A year that has its own keeps it."""
        policies = PostgresAnnualPolicyAdminRepository(self.conn)
        old = next((p for p in policies.list(self.s, source) if p["status"] == "ACTIVE"), None)
        if old is None or policies.list(self.s, target):
            return 0
        draft = policies.create_draft(self.s, target, self.span(target).start, by, old["id"])
        if in_force:
            activate_annual_policy(self.conn, school_id=self.s, academic_year_id=target, policy_id=draft["id"], actor_id=by)
        return len(draft["rules"])

    def arrivals_missing(self, year_id):
        return self._run("""SELECT EXISTS(SELECT 1 FROM tariffs t JOIN fee_types f ON f.id=t.fee_type_id AND f.school_id=t.school_id
            WHERE t.school_id=:s AND t.academic_year_id=:y AND t.enabled AND f.enabled AND f.periodicity='MONTHLY'
              AND NOT EXISTS(SELECT 1 FROM finance_exigibility_rules r JOIN finance_exigibility_policies p ON p.id=r.policy_id AND p.school_id=r.school_id
                             WHERE p.school_id=:s AND p.academic_year_id=:y AND p.status='ACTIVE' AND r.fee_type_id=f.id))""", y=year_id).scalar_one()

    def copy_discounts(self, source, target):
        return self._run("""INSERT INTO school_benefit_policies(school_id,academic_year_id,benefit_type,enabled,min_children,max_beneficiaries,discount_percent,free_beneficiaries,
                   applies_to_fee_code,applies_to_fee_codes,per_group,selection_mode,notes)
            SELECT school_id,CAST(:to AS uuid),benefit_type,enabled,min_children,max_beneficiaries,discount_percent,free_beneficiaries,
                   applies_to_fee_code,applies_to_fee_codes,per_group,selection_mode,notes
            FROM school_benefit_policies WHERE school_id=:s AND academic_year_id=:y AND enabled
            ON CONFLICT (school_id,academic_year_id,benefit_type) DO NOTHING""", y=source, to=target).rowcount

    def copy_admission(self, source, target):
        """The list is taken whole, or not at all when the new year already has its own."""
        return self._run(f"""WITH twin AS (SELECT c.id::text AS was,t.id::text AS now FROM {TWINS})
            INSERT INTO school_admission_conditions(school_id,academic_year_id,fee_type_id,label,scope_type,scope_ref,scope_refs,required,payment_timing,bundle_code,can_pay_later,sort_order)
            SELECT a.school_id,CAST(:to AS uuid),a.fee_type_id,a.label,a.scope_type,CASE WHEN a.scope_type='CLASS' THEN coalesce((SELECT now FROM twin WHERE was=a.scope_ref),a.scope_ref) ELSE a.scope_ref END,
                   CASE WHEN a.scope_type='CLASS' AND a.scope_refs IS NOT NULL THEN (SELECT array_agg(now::varchar(64)) FROM twin WHERE was=ANY(a.scope_refs)) ELSE a.scope_refs END,
                   a.required,a.payment_timing,a.bundle_code,a.can_pay_later,a.sort_order
            FROM school_admission_conditions a WHERE a.school_id=:s AND a.academic_year_id=:y AND a.active
              AND (a.scope_type<>'CLASS' OR EXISTS(SELECT 1 FROM twin WHERE was=a.scope_ref OR was=ANY(a.scope_refs)))
              AND NOT EXISTS(SELECT 1 FROM school_admission_conditions n WHERE n.school_id=:s AND n.academic_year_id=:to)""", y=source, to=target).rowcount

    def copy_programmes(self, source, target, by):
        """The official class of each class, then the programme in use of each official class, with its courses."""
        self._run(f"""INSERT INTO pedagogy_class_links(class_id,school_id,ref_class_code,linked_by)
            SELECT t.id,l.school_id,l.ref_class_code,CAST(:u AS uuid) FROM pedagogy_class_links l JOIN (SELECT c.id AS was,t.id FROM {TWINS}) t ON t.was=l.class_id
            ON CONFLICT (class_id) DO NOTHING""", y=source, to=target, u=by)
        made = self._run("""INSERT INTO pedagogy_programmes(school_id,academic_year_id,ref_class_code,structure,status,based_on_version,created_by,validated_by,validated_at)
            SELECT p.school_id,CAST(:to AS uuid),p.ref_class_code,p.structure,'VALIDATED',p.based_on_version,CAST(:u AS uuid),CAST(:u AS uuid),now() FROM pedagogy_programmes p
            WHERE p.school_id=:s AND p.academic_year_id=:y AND p.status='VALIDATED'
              AND NOT EXISTS(SELECT 1 FROM pedagogy_programmes n WHERE n.school_id=:s AND n.academic_year_id=:to AND n.ref_class_code=p.ref_class_code AND n.status<>'ARCHIVED')""",
                         y=source, to=target, u=by).rowcount
        self._run("""INSERT INTO pedagogy_programme_lines(programme_id,school_id,course_code,sort_order,source,mandatory,has_exam,calculable,semester_structure,domain,subdomain,
                   max_p1,max_p2,max_ex1,max_p3,max_p4,max_ex2,max_p5,max_p6,max_ex3,taught)
            SELECT n.id,l.school_id,l.course_code,l.sort_order,l.source,l.mandatory,l.has_exam,l.calculable,l.semester_structure,l.domain,l.subdomain,
                   l.max_p1,l.max_p2,l.max_ex1,l.max_p3,l.max_p4,l.max_ex2,l.max_p5,l.max_p6,l.max_ex3,l.taught
            FROM pedagogy_programmes n JOIN pedagogy_programmes p ON p.school_id=n.school_id AND p.academic_year_id=:y AND p.status='VALIDATED' AND p.ref_class_code=n.ref_class_code
            JOIN pedagogy_programme_lines l ON l.programme_id=p.id
            WHERE n.school_id=:s AND n.academic_year_id=:to AND n.status='VALIDATED' AND NOT EXISTS(SELECT 1 FROM pedagogy_programme_lines x WHERE x.programme_id=n.id)""",
                  y=source, to=target)
        return made

    def copy_criteria(self, source, target):
        return self._run(f"""INSERT INTO pedagogy_deliberation_criteria(school_id,academic_year_id,scope,scope_key,deliberate_from,success,light_margin,max_light,financial_courses)
            SELECT k.school_id,CAST(:to AS uuid),k.scope,coalesce(t.now,k.scope_key),k.deliberate_from,k.success,k.light_margin,k.max_light,k.financial_courses
            FROM pedagogy_deliberation_criteria k LEFT JOIN (SELECT c.id::text AS was,t.id::text AS now FROM {TWINS}) t ON k.scope='CLASS' AND t.was=k.scope_key
            WHERE k.school_id=:s AND k.academic_year_id=:y AND (k.scope<>'CLASS' OR t.now IS NOT NULL)
            ON CONFLICT (school_id,academic_year_id,scope,scope_key) DO NOTHING""", y=source, to=target).rowcount
