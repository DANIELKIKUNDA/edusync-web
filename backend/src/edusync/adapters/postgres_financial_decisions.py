"""Financial decisions in PostgreSQL (N3-C, copied from the Desktop app/db/financial_decisions.py; the rules live in
finance_controls/domain/decisions.py).

Web mapping: the charge net (after the benefit discount, L3) is the base and is never rewritten; what remains payable is
net minus the applications (finance_charge_decision_amount). The credit a decision creates when more was already settled than
the new net is a « fonds anticipé » of origin DECISION_CREDIT (N3-D, postgres_advance_funds.py).
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.engine import Connection

from edusync.modules.finance_controls.domain.decisions import money, position, reductions, settlement_status


class PostgresFinancialDecisionsRepository:
    def __init__(self, connection: Connection):
        self.c = connection

    def _charges(self, school_id: UUID, enrollment_id: UUID) -> list[dict[str, Any]]:
        rows = self.c.execute(text("""SELECT fc.id, fc.label, fc.currency, fc.net_amount, fc.gross_amount, fc.discount_amount, fc.paid_amount, fc.due_date,
                   fc.period_label, fc.status, upper(coalesce(ft.code,'')) AS fee_code, upper(coalesce(cat.code,'')) AS fee_category,
                   ft.label AS fee_label
              FROM finance_charges fc LEFT JOIN fee_types ft ON ft.id=fc.fee_type_id LEFT JOIN fee_categories cat ON cat.id=ft.category_id
             WHERE fc.school_id=:s AND fc.enrollment_id=:e ORDER BY fc.due_date NULLS FIRST, fc.period_order NULLS FIRST, fc.created_at"""),
            {"s": school_id, "e": enrollment_id}).mappings().all()
        return [dict(r) for r in rows]

    def recalculate(self, school_id: UUID, enrollment_id: UUID) -> list[dict[str, Any]]:
        """Desktop recalculate_enrollment_financial_decisions (applications rebuilt; charge net never rewritten)."""
        decisions = [dict(r) for r in self.c.execute(text("""SELECT * FROM finance_decisions WHERE school_id=:s AND enrollment_id=:e AND status='ACTIVE'
            ORDER BY priority, id"""), {"s": school_id, "e": enrollment_id}).mappings().all()]
        charges = self._charges(school_id, enrollment_id)
        self.c.execute(text("""DELETE FROM finance_decision_applications WHERE school_id=:s AND charge_id IN
            (SELECT id FROM finance_charges WHERE school_id=:s AND enrollment_id=:e)"""), {"s": school_id, "e": enrollment_id})
        outside, applied = self._outside([ch["id"] for ch in charges]), [(ch, reductions(ch, decisions)) for ch in charges]
        rows = [{"s": school_id, "d": r.decision_id, "c": ch["id"], "b": money(ch["net_amount"]), "a": r.amount, "n": r.net_after} for ch, taken in applied for r in taken]
        if rows:
            self.c.execute(text("""INSERT INTO finance_decision_applications(school_id,decision_id,charge_id,base_amount,applied_amount,net_after)
                VALUES(:s,:d,:c,:b,:a,:n)"""), rows)
        from edusync.adapters.postgres_advance_funds import PostgresAdvanceFundsRepository
        funds = PostgresAdvanceFundsRepository(self.c)
        for ch, taken in applied:
            # G-DEC-6 — Desktop: settled above the new net becomes a credit (advance fund of origin DECISION_CREDIT).
            net = taken[-1].net_after if taken else money(ch["net_amount"])
            credit = money(ch["paid_amount"]) + money(outside.get(ch["id"])) - net
            if credit > 0:
                funds.ensure_decision_credit(school_id, enrollment_id=enrollment_id, charge=ch, credit=credit, decision_id=taken[-1].decision_id if taken else None)
        return [{"decision_id": str(r["d"]), "charge_id": str(r["c"]), "applied": str(r["a"]), "net_after": str(r["n"])} for r in rows]

    def _outside(self, charge_ids: list[UUID]) -> dict[UUID, Decimal]:
        """Settled outside the cash desk, per charge."""
        return dict(self.c.execute(text("SELECT charge_id,sum(amount) FROM finance_charge_regularizations WHERE charge_id=ANY(CAST(:c AS uuid[])) GROUP BY charge_id"),
                                   {"c": [str(x) for x in charge_ids]}).tuples().all())

    # ---------- read models ----------
    def explanation(self, school_id: UUID, charge_id: UUID) -> dict[str, Any]:
        ch = self.c.execute(text("""SELECT fc.*, e.student_id FROM finance_charges fc JOIN enrollments e ON e.id=fc.enrollment_id
            WHERE fc.id=:c AND fc.school_id=:s"""), {"c": charge_id, "s": school_id}).mappings().first()
        if not ch:
            raise LookupError("Charge introuvable")
        return {"charge": dict(ch), **self._explained([dict(ch)])[ch["id"]]}

    def _explained(self, charges: list[dict[str, Any]]) -> dict[UUID, dict[str, Any]]:
        """Every fee explained, in three reads whatever their number."""
        ids = [ch["id"] for ch in charges]
        params = {"c": [str(x) for x in ids]}
        apps, resp, outside = {x: [] for x in ids}, {x: [] for x in ids}, self._outside(ids)
        for r in self.c.execute(text("""SELECT a.charge_id, a.base_amount, a.applied_amount, a.net_after, d.id AS decision_id, d.decision_type AS decision_kind,
                d.value_type, d.value_amount, d.reason, d.reference, d.priority, d.scope_type
              FROM finance_decision_applications a JOIN finance_decisions d ON d.id=a.decision_id AND d.status='ACTIVE'
             WHERE a.charge_id=ANY(CAST(:c AS uuid[])) ORDER BY d.priority, d.id"""), params).mappings():
            row = dict(r)
            apps[row.pop("charge_id")].append(row)
        for r in self.c.execute(text("""SELECT * FROM finance_charge_responsibilities WHERE charge_id=ANY(CAST(:c AS uuid[])) AND status='PLANNED'
            ORDER BY created_at"""), params).mappings():
            resp[r["charge_id"]].append(dict(r))
        return {ch["id"]: {**position(ch, apps[ch["id"]], outside.get(ch["id"])), "decisions": apps[ch["id"]], "responsibilities": resp[ch["id"]]} for ch in charges}

    def operator_view(self, school_id: UUID, student_id: UUID, year_id: UUID | None = None) -> dict[str, Any]:
        enr = self.c.execute(text("""SELECT e.id, e.academic_year_id, y.label AS year_label, s.last_name, s.middle_name, s.first_name, s.matricule, sc.label AS class_label
              FROM enrollments e JOIN academic_years y ON y.id=e.academic_year_id JOIN students s ON s.id=e.student_id JOIN school_classes sc ON sc.id=e.class_id
             WHERE e.school_id=:s AND e.student_id=:st AND (CAST(:y AS uuid) IS NULL OR e.academic_year_id=CAST(:y AS uuid))
             ORDER BY (y.status='ACTIVE') DESC, y.start_date DESC LIMIT 1"""), {"s": school_id, "st": student_id, "y": str(year_id) if year_id else None}).mappings().first()
        if not enr:
            raise LookupError("Inscription introuvable pour cet élève")
        rows, charges, lives = [], self._charges(school_id, enr["id"]), {}
        explained = self._explained(charges)
        for r in self.c.execute(text("""SELECT ls.charge_id, ls.effective_on, ls.reason, coalesce(ev.cause,ev.event_type) AS event_type FROM finance_charge_lifecycle_states ls
                JOIN student_status_events ev ON ev.id=ls.event_id WHERE ls.charge_id=ANY(CAST(:c AS uuid[]))"""), {"c": [str(ch["id"]) for ch in charges]}).mappings():
            lives.setdefault(r["charge_id"], {k: r[k] for k in ("effective_on", "reason", "event_type")})
        for ch in charges:
            ex, life = explained[ch["id"]], lives.get(ch["id"])
            status = settlement_status(ex, life is not None)
            rows.append({"id": str(ch["id"]), "label": ch["label"], "period_label": ch["period_label"], "currency": ch["currency"], "due_date": ch["due_date"],
                         "gross": ex["gross"], "net": ex["net_after_decisions"], "settled": ex["settled"], "remaining": ex["remaining"], "status": status,
                         "decisions": ex["decisions"], "responsibility": ex["responsibilities"][0] if ex["responsibilities"] else None,
                         "fee_code": ch["fee_code"] or None, "fee_label": ch["fee_label"],   # multi-fee exemptions (2026-10-24)
                         "lifecycle": life})
        events = [dict(r) for r in self.c.execute(text("""SELECT coalesce(cause,event_type) AS event_type, effective_date, reason, destination, created_at FROM student_status_events
            WHERE school_id=:s AND student_id=:st ORDER BY created_at DESC"""), {"s": school_id, "st": student_id}).mappings().all()]
        summary: dict[str, dict[str, str]] = {}
        for r in rows:
            b = summary.setdefault(r["currency"], {"net": Decimal("0"), "settled": Decimal("0"), "remaining": Decimal("0")})
            for k in ("net", "settled", "remaining"):
                b[k] += money(r[k])
        return {"student": {k: (str(v) if isinstance(v, UUID) else v) for k, v in dict(enr).items()}, "charges": rows, "events": events,
                "summary": {cur: {k: str(v) for k, v in b.items()} for cur, b in summary.items()}}

    def follow_up(self, school_id: UUID, year_id: UUID | None = None, scope: dict | None = None) -> dict[str, Any]:
        scope = scope or {'scope_all': True, 'scope_cids': []}
        y = self.c.execute(text("""SELECT id FROM academic_years WHERE school_id=:s AND (CAST(:y AS uuid) IS NULL OR id=CAST(:y AS uuid))
            ORDER BY (status='ACTIVE') DESC, start_date DESC LIMIT 1"""), {"s": school_id, "y": str(year_id) if year_id else None}).scalar_one_or_none()
        decisions = [dict(r) for r in self.c.execute(text("""SELECT d.*, s.matricule, concat_ws(' ', s.last_name, s.middle_name, s.first_name) AS student,
                sc.label AS class_label, (SELECT count(*) FROM finance_decision_applications a WHERE a.decision_id=d.id) AS application_count
              FROM finance_decisions d JOIN enrollments e ON e.id=d.enrollment_id JOIN students s ON s.id=e.student_id JOIN school_classes sc ON sc.id=e.class_id
             WHERE d.school_id=:s AND e.academic_year_id=:y AND (CAST(:scope_all AS boolean) OR e.class_id=ANY(CAST(:scope_cids AS uuid[]))) ORDER BY (d.status='ACTIVE') DESC, d.created_at DESC"""), {"s": school_id, "y": y, **scope}).mappings().all()]
        responsibilities = [dict(r) for r in self.c.execute(text("""SELECT cr.*, s.matricule, concat_ws(' ', s.last_name, s.middle_name, s.first_name) AS student,
                fc.label AS fee_label, fc.due_date
              FROM finance_charge_responsibilities cr JOIN finance_charges fc ON fc.id=cr.charge_id JOIN enrollments e ON e.id=fc.enrollment_id
              JOIN students s ON s.id=e.student_id WHERE cr.school_id=:s AND e.academic_year_id=:y AND (CAST(:scope_all AS boolean) OR e.class_id=ANY(CAST(:scope_cids AS uuid[])))
             ORDER BY (cr.status='PLANNED') DESC, fc.due_date, cr.created_at DESC"""), {"s": school_id, "y": y, **scope}).mappings().all()]
        return {"year_id": str(y) if y else None, "decisions": decisions, "responsibilities": responsibilities}
