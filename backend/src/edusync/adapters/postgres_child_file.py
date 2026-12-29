"""One pupil read for his parent (the caller has already checked the family). Read only; the rules stay in the domains."""
from __future__ import annotations

from datetime import date
from functools import cached_property
from uuid import UUID

from sqlalchemy import text

from edusync.adapters.charge_balance import outside_cash
from edusync.adapters.documents import bulletin_pdf as bp
from edusync.adapters.documents.receipts import receipt_pdf
from edusync.adapters.postgres_attendance_conduct import PostgresCallsForConduct
from edusync.adapters.postgres_bulletin_reader import PostgresBulletinReader
from edusync.adapters.postgres_conduct import PostgresConductDesk
from edusync.adapters.postgres_homework import homework_of_class
from edusync.adapters.postgres_pedagogy_results import PostgresClassReader
from edusync.adapters.postgres_receipts import PostgresReceiptReader
from edusync.modules.attendance.application.conduct import ConductFromCalls
from edusync.modules.attendance.domain.absence import REASONS
from edusync.modules.finance_checkout.application.receipt_queries import signed
from edusync.modules.parents.domain.homework import Task
from edusync.modules.parents.domain.money import Charge
from edusync.modules.parents.domain.school_results import Course
from edusync.modules.parents.domain.presence import Missed
from edusync.modules.parents.ports.child_file import Proclaimed
from edusync.modules.pedagogy.application.bulletins import BulletinQueries
from edusync.modules.pedagogy.application.class_results import ClassSheetQueries
from edusync.modules.pedagogy.domain import conduct as cd
from edusync.modules.pedagogy.domain import results as rs
from edusync.modules.pedagogy.domain.grades import COLUMN_OF
from edusync.shared.application.context import ActorContext

PERIODS = rs.PERIODS


class PostgresChildFile:
    def __init__(self, conn, school_id, student_id, class_id, today: date, cashiers=None):
        self.conn, self.today, self.cashiers = conn, today, cashiers
        self.ids = {"s": str(school_id), "p": str(student_id), "c": str(class_id)}

    def _run(self, sql: str, **params):
        return self.conn.execute(text(sql), {**self.ids, **params})

    @cached_property
    def _enrollment(self) -> dict:
        return dict(self._run("""SELECT e.id::text AS id,e.academic_year_id::text AS year_id FROM enrollments e JOIN academic_years y ON y.id=e.academic_year_id AND y.status='ACTIVE'
            WHERE e.school_id=:s AND e.student_id=:p AND e.status='VALIDATED'""").mappings().one())

    @cached_property
    def _class(self) -> dict:
        row = PostgresClassReader(self.conn, self.ids["s"]).class_(self.ids["c"], self._enrollment["year_id"], None)
        return dict(row) if row else {}

    def homework(self, since):
        return [Task(**r) for r in homework_of_class(self.conn, self.ids["s"], self.ids["c"], since)]

    # --- money ---------------------------------------------------------------------------------------------------------
    def charges(self):
        return self._charges

    @cached_property
    def _charges(self) -> list[Charge]:
        return [Charge(r["label"], r["currency"], r["expected"], min(r["settled"], r["expected"]), r["due_date"]) for r in self._run(f"""
            SELECT coalesce(fc.period_label,fc.label) AS label,fc.currency,fc.due_date,greatest(fc.net_amount-finance_charge_decision_amount(fc.id),0) AS expected,
                   fc.paid_amount+{outside_cash('fc')}+coalesce((SELECT sum(t.amount) FROM finance_advance_targets t WHERE t.school_id=fc.school_id AND t.charge_id=fc.id),0) AS settled
            FROM finance_charges fc WHERE fc.school_id=:s AND fc.enrollment_id=:e AND fc.status='ACTIVE'
            ORDER BY fc.due_date NULLS FIRST,fc.created_at""", e=self._enrollment["id"]).mappings()]

    def payments(self):
        return self._payments

    @cached_property
    def _payments(self) -> list[dict]:
        return [{**r, "amount": str(r["amount"]), "for": list(r["for"] or [])} for r in self._run("""
            SELECT p.id::text AS id,p.receipt_number AS receipt,p.created_at AS paid_at,p.amount,p.currency,EXISTS(SELECT 1 FROM finance_payment_reversals r WHERE r.payment_id=p.id) AS cancelled,
                   (SELECT array_agg(coalesce(fc.period_label,fc.label) ORDER BY fc.due_date NULLS FIRST) FROM finance_payment_allocations a JOIN finance_charges fc ON fc.id=a.charge_id
                    WHERE a.payment_id=p.id) AS "for"
            FROM finance_payments p WHERE p.school_id=:s AND p.enrollment_id=:e ORDER BY p.created_at DESC""", e=self._enrollment["id"]).mappings()]

    def receipt(self, payment_id):
        reader = PostgresReceiptReader(self.conn, UUID(self.ids["s"]))
        return receipt_pdf(school=reader.letterhead(), receipts=[{**signed(reader.facts(payment_id), self.cashiers), "parent_copy": True}], fmt="80MM")

    # --- results -------------------------------------------------------------------------------------------------------
    def proclaimed(self):
        return self._proclaimed

    @cached_property
    def _proclaimed(self) -> list[Proclaimed]:
        rows = self._run("""SELECT p.column_code,p.proclaimed_at::date AS on_day,p.classified,r.line FROM pedagogy_proclamations p
            CROSS JOIN LATERAL (SELECT x AS line FROM jsonb_array_elements(p.snapshot->'results') x WHERE x->>'student_id'=:p) r
            WHERE p.school_id=:s AND p.class_id=:c AND p.academic_year_id=:y AND p.status='PROCLAIMED' ORDER BY p.proclaimed_at DESC""", y=self._enrollment["year_id"]).mappings().all()
        if not rows or not self._class.get("programme_id"):
            return []
        structure, lines = self._class["structure"] or "SEMESTRIEL", self._lines
        marks: dict[str, dict[str, int | None]] = {}
        for g in self._run("""SELECT course_code,period_code,value FROM pedagogy_grades WHERE school_id=:s AND student_id=:p AND class_id=:c AND academic_year_id=:y AND status='NOTE'""",
                           y=self._enrollment["year_id"]).mappings():
            marks.setdefault(g["course_code"], {})[g["period_code"]] = g["value"]
        out = []
        for r in rows:
            cells = [(line, *rs.course_cell(line, structure, r["column_code"], marks.get(line.course_code, {}))) for line in lines]
            told = r["line"]
            out.append(Proclaimed(r["column_code"], rs.LABELS[r["column_code"]], r["on_day"], told["status"], told["place"], r["classified"], told["total"], told["maximum"],
                                  (told["percent"] or "").replace(".", ","), [Course(line.label, points, top, line.calculable) for line, points, top in cells if top > 0]))
        return out

    @cached_property
    def _lines(self) -> list[rs.Line]:
        return [rs.Line(r["course_code"], r["label"], {code: int(r[col]) for code, col in COLUMN_OF.items()}, calculable=r["calculable"], has_exam=r["has_exam"])
                for r in PostgresClassReader(self.conn, self.ids["s"]).programme(self._class["programme_id"])]

    # --- bulletin ------------------------------------------------------------------------------------------------------
    @cached_property
    def _reader(self) -> ActorContext:
        """No member of the staff: the readers of the school only need to know which school."""
        return ActorContext(user_id=UUID(int=0), school_id=UUID(self.ids["s"]), membership_id=None, permissions=frozenset())

    @cached_property
    def _bulletins(self) -> PostgresBulletinReader:
        return PostgresBulletinReader(self.conn, self._reader, self.today)

    def has_bulletin(self):
        ref = self._class.get("ref_class_code")
        return bool(ref and self._class.get("programme_id")) and bp.ready(ref, self._lines, self._bulletins.official(ref))

    def bulletin(self, proclaimed):
        year = dict(self._run("SELECT id,label FROM academic_years WHERE school_id=:s AND id=:y", y=self._enrollment["year_id"]).mappings().one())
        sheet = ClassSheetQueries(PostgresClassReader(self.conn, self.ids["s"])).sheet(year, UUID(self.ids["c"]))
        found = BulletinQueries(self._bulletins).file(sheet, student_id=self.ids["p"], proclaimed=[c.code for c in proclaimed])
        note = f"Copie pour la famille, au {self.today:%d/%m/%Y} : résultats déjà proclamés. L’original est remis par l’école."
        return bp.bulletins_pdf(found.ref_class, found.lines, found.school, found.pupils, found.year_label, found.official, note)

    # --- presence ------------------------------------------------------------------------------------------------------
    def days_called(self):
        return self._run("""SELECT count(DISTINCT r.day) FROM attendance_marks m JOIN attendance_rolls r ON r.id=m.roll_id
            WHERE m.school_id=:s AND m.student_id=:p AND r.academic_year_id=:y""", y=self._enrollment["year_id"]).scalar_one()

    def missed(self):
        return self._missed

    @cached_property
    def _missed(self) -> list[Missed]:
        rows = self._run("""SELECT r.day,bool_and(m.status='ABSENT') AS absent,
                   (SELECT x.reason FROM attendance_excuses x WHERE x.school_id=m.school_id AND x.student_id=m.student_id AND x.removed_at IS NULL
                      AND r.day BETWEEN x.starts_on AND x.ends_on ORDER BY x.created_at DESC LIMIT 1) AS reason
            FROM attendance_marks m JOIN attendance_rolls r ON r.id=m.roll_id
            WHERE m.school_id=:s AND m.student_id=:p AND r.academic_year_id=:y
            GROUP BY m.school_id,m.student_id,r.day HAVING bool_and(m.status='ABSENT') OR bool_or(m.status='LATE') ORDER BY r.day DESC""", y=self._enrollment["year_id"]).mappings()
        return [Missed(r["day"], "ABSENT" if r["absent"] else "LATE", REASONS.get(r["reason"], r["reason"]) if r["reason"] else None) for r in rows]

    # --- conduct -------------------------------------------------------------------------------------------------------
    def conduct(self):
        structure, year = self._class.get("structure") or "SEMESTRIEL", self._enrollment["year_id"]
        periods = {r["code"]: dict(r) for r in self._run("""SELECT p.code,p.sort_order,p.starts_on,p.ends_on,p.entry_closed_at IS NOT NULL AS closed
            FROM pedagogy_calendar_periods p JOIN pedagogy_calendars k ON k.id=p.calendar_id
            WHERE k.school_id=:s AND k.academic_year_id=:y AND k.structure=:t ORDER BY p.sort_order""", y=year, t=structure).mappings()}
        desk = PostgresConductDesk(self.conn)
        settings = desk.settings(self.ids["s"]) or cd.DEFAULT_SETTINGS
        called = [f for f in ConductFromCalls(PostgresCallsForConduct(self.conn, self._reader), periods, self.today).open_facts(self.ids["c"])
                  if f["student_id"] == self.ids["p"]] if periods else []
        out = []
        for code in PERIODS:
            if code not in periods or periods[code]["starts_on"] > self.today:
                continue
            facts = [{"code": f["rule_code"], "label": f["rule_label"], "points": f["points"], "day": f["occurred_on"]} for f in desk.facts(self.ids["s"], year, code, self.ids["p"])]
            facts += [{"code": f["code"], "label": f["label"], "points": f["points"], "day": f["day"]} for f in called if f["period"] == code]
            changed = desk.adjustments(self.ids["s"], year, code).get(self.ids["p"], 0)
            result = cd.compute([{"code": f["code"], "points": f["points"]} for f in facts], adjustment=changed, **settings)
            out.append({"code": code, "label": rs.LABELS[code], "closed": periods[code]["closed"], "points": result["points"], "mention": result["mention_label"],
                        "adjustment": changed, "facts": [{k: f[k] for k in ("label", "points", "day")} for f in sorted(facts, key=lambda f: f["day"], reverse=True)]})
        return out[::-1]
